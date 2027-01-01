# Current Build Score Breakdown & Save Expansion Fix Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix equipped Core Expansion reading from `AC60000.sl2` saves and display the current build's score, delta vs. Top #1, Expansion name, and per-category score breakdown inside **Current Build Diagnosis** (`#baselineAnalysis`).

**Architecture:** Fix `EquipData` offset `0x118` in `backend/save_parser.py` using the verified `75000000`–`75030000` Expansion IDs. Extract a single shared `_score_components` helper in `backend/scoring.py` that drives both `score_build` and a new `score_build_breakdown`, attach `score_breakdown` to `baseline` in `backend/optimizer.py`, and render the score header + 6-category strip inside `#baselineAnalysis` in `static/app.js` / `static/style.css` (reusing the existing `optimize` payload so both FastAPI and GitHub Pages stay in sync).

**Tech Stack:** Python (`unittest`), Vanilla JS (`node --test`), CSS.

**Spec:** [2027-01-02-current-build-score-and-expansion-design.md](../specs/2027-01-02-current-build-score-and-expansion-design.md)

## Global Constraints

- No new HTTP endpoints or changes to `backend/main.py`, `pages/pyodide-bridge.js`, `data/id_map.json`, or `data/parts_data.json`.
- Do not change `score_build` ranking weights or output values.
- Use only the verified Expansion IDs from `scripts/build_arena_data.py`: `75000000` (`ASSAULT ARMOR`), `75010000` (`PULSE ARMOR`), `75020000` (`PULSE PROTECTION`), `75030000` (`TERMINAL ARMOR`).
- Keep `backend/save_parser.py` strictly read-only and do not touch the unrelated pre-existing `test_real_save_if_present` AP mismatch (`9650 != 9130`).
- Do not commit untracked files under `docs/` that were already present before this task.

## Review Focus

- `EquipData` offset `0x118` holds `0` or `0xFFFFFFFF` or an unknown ID -> `equipped["expansion"]` must be `None`, not raise or guess.
- `baseline_stats["valid"]` is `False` (overburdened / EN shortfall) -> `baseline["score"]` is `None`, `baseline["score_breakdown"]` is `None`, and UI shows an `Invalid build` badge instead of `NaN` or `null`.
- `res.builds` is empty or `res.builds[0].score` is missing -> UI renders `Score <X>` without a broken delta vs. `#1`.
- Infinite EN mission (`mission.infinite_en = True`) -> `score_breakdown["weights"]["en"]` is `0.0` so UI reflects the effective weight actually used in `total`.
- Non-zero `required_bonus` on mission required weapons -> included in `baseline["score"]` and `baseline["score_breakdown"]["total"]` and shown separately when non-zero.

---

### Task 1: Read equipped Expansion slot in `backend/save_parser.py`

**Files:**
- Modify: `backend/save_parser.py:30-50`
- Test: `tests/test_core.py` (inside `TestSaveParser`)

**Interfaces:**
- Produces: `EXPANSION_IDS: dict[int, str]` and `("expansion", 0x118, EXPANSION_IDS)` entry in `EQ_SLOT_OFFSETS`.

- [ ] **Step 1: Write the failing test `test_parse_save_reads_equipped_expansion` in `tests/test_core.py`**

Build synthetic `.sl2` buffers using the existing `TestSaveParser` pattern (`sec` + AES encrypt with `SL2_AES_KEY`):
- Offset `0x118 = 75010000` -> `parsed["equipped"]["expansion"] == "PULSE ARMOR"`.
- Offset `0x118 = 75000000` -> `"ASSAULT ARMOR"`.
- Offset `0x118 = 0xFFFFFFFF` -> `None`.
- Offset `0x118 = 0` -> `None`.
- Offset `0x118 = 75999999` (unknown ID) -> `None`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core -k test_parse_save_reads_equipped_expansion`
Expected: FAIL (`None != 'PULSE ARMOR'`).

- [ ] **Step 3: Add `EXPANSION_IDS` and `("expansion", 0x118, EXPANSION_IDS)` in `backend/save_parser.py`**

Define `EXPANSION_IDS: dict[int, str]` with the 4 verified IDs (`75000000`–`75030000`), append `("expansion", 0x118, EXPANSION_IDS)` to `EQ_SLOT_OFFSETS`. Leave inventory parsing unchanged (`OsReinforce` already handles unlocked expansions).

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m unittest tests.test_core -k test_parse_save_reads_equipped_expansion`
Expected: PASS.

---

### Task 2: Add shared `_score_components`, `score_build_breakdown`, and attach to `baseline`

**Files:**
- Modify: `backend/scoring.py:161-598`
- Modify: `backend/optimizer.py:1487-1505`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces:
  - `score_build_breakdown(stats: dict[str, Any], weights: dict[str, float], preset_id: str = "pve_mission", archetype_id: str | None = None, mission: dict[str, Any] | None = None, use_mission_preset: bool = True) -> dict[str, Any] | None` returning `None` when `not stats["valid"]`, else:
    `{"ap": float, "stability": float, "speed": float, "en": float, "stagger": float, "damage": float, "weights": dict[str, float], "weighted_raw": float, "adjustments": float, "empty_penalty": float, "required_bonus": float, "total": float}`
    (category scores scaled `round(s_cat * 100.0, 1)`; `weighted_raw`, `adjustments`, `empty_penalty`, `required_bonus` rounded to 1 decimal; `empty_penalty` is negative or `0.0`; `total` rounded to 2 decimals matching `score_build`).
  - `baseline["score_breakdown"]` dict (or `None` when invalid) in `optimize_builds`.
- Consumes: existing `score_build`, `_required_weapon_bonus`, `classify_archetype`.

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add `test_score_build_breakdown_matches_score_build_and_baseline`:
- Assert `score_build_breakdown(st, weights, "pve_boss")["total"] == score_build(st, weights, "pve_boss")`.
- Assert keys `("ap", "stability", "speed", "en", "stagger", "damage", "weights", "weighted_raw", "adjustments", "empty_penalty", "required_bonus", "total")` exist.
- Assert invalid stats (`valid=False`) returns `None`.
- Assert Infinite EN mission sets `bd["weights"]["en"] == 0.0`.
- Assert `optimize_builds(..., current_build=valid_build)` sets `res["baseline"]["score_breakdown"]["total"] == res["baseline"]["score"]`.
- Assert `optimize_builds(..., current_build=overburdened_build)` sets `baseline["score"] is None` and `baseline["score_breakdown"] is None`.
- Assert a mission with a matching required weapon adds `required_bonus > 0` to `baseline["score_breakdown"]` and `total == score`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core -k test_score_build_breakdown_matches_score_build_and_baseline`
Expected: FAIL (`ImportError: cannot import name 'score_build_breakdown'`).

- [ ] **Step 3: Implement `_score_components` and `score_build_breakdown` in `backend/scoring.py`, and attach to `baseline` in `backend/optimizer.py`**

Move `score_build`'s body into `_score_components(...) -> tuple[float, dict[str, Any] | None]` (no formula change). Have `score_build` return `_score_components(...)[0]` and `score_build_breakdown` return `_score_components(...)[1]`. In `backend/optimizer.py`, call `score_build_breakdown`, compute `req_bonus`, set `base_bd["required_bonus"] = round(req_bonus, 1)` and `base_bd["total"] = base_sc`, and include `"score_breakdown": base_bd` in `baseline`.

- [ ] **Step 4: Run test to verify pass**

Run: `python -m unittest tests.test_core -k test_score_build_breakdown_matches_score_build_and_baseline`
Expected: PASS.

---

### Task 3: Render score, delta vs. #1, Expansion, and breakdown strip in `#baselineAnalysis`

**Files:**
- Modify: `static/app.js:1286-1305`
- Modify: `static/style.css` (near `.analysis-panel`)
- Test: `tests/test_app.js`

**Interfaces:**
- Consumes: `res.baseline.score`, `res.baseline.score_breakdown`, `res.baseline.stats.expansion`, `res.builds[0].score`.

- [ ] **Step 1: Write failing JS test in `tests/test_app.js`**

Add `test("renderResults shows current build score, delta vs #1, expansion, and breakdown strip")`:
- Case 1 (valid baseline + `res.builds = [{ score: 112.2, ... }]`, `baseline.score = 103.8`, `baseline.stats.expansion = "PULSE ARMOR"`, `baseline.score_breakdown` with all 6 categories + `adjustments: 6.5`, `empty_penalty: 0`, `required_bonus: 0`): assert `#baselineAnalysis` HTML contains `Score 103.8`, `-8.4 vs #1`, `PULSE ARMOR`, and all 6 category labels/values (`AP`, `Stab`, `Speed`, `EN`, `Stagger`, `Dmg`) plus `Adjustments`.
- Case 2 (`baseline.score = null`, `baseline.score_breakdown = null`, `baseline.stats.expansion = "(NOTHING)"`): assert HTML contains `Invalid build` and `(NOTHING)`, no `NaN`, no breakdown strip.
- Case 3 (`res.builds = []` or missing `res.builds[0].score`, valid `baseline.score = 95.0`): assert HTML contains `Score 95.0` and does not contain `vs #1`.

- [ ] **Step 2: Run JS test to verify it fails**

Run: `node --test tests/test_app.js`
Expected: FAIL (missing `Score 103.8` / breakdown strip).

- [ ] **Step 3: Update `#baselineAnalysis` rendering in `static/app.js` and add compact CSS in `static/style.css`**

In `renderResults`:
- Header right side: render `.score-badge` with `Score X.X` + delta chip (`+/-X.X vs #1` when `res.builds && res.builds[0] && typeof res.builds[0].score === "number"`), or warning badge `Invalid build` when `res.baseline.score === null`.
- Subtitle: append `• Expansion: ${escapeHtml(bst.expansion || "(NOTHING)")}`.
- Breakdown strip: compact 6-cell flex/grid (`AP`, `Stab`, `Speed`, `EN`, `Stagger`, `Dmg`) showing each category score (muted with `(off)` when `bd.weights.en === 0`), plus small adjustment chips (`Adjustments`, and `Required weapon` / `Empty slots` only when non-zero).
- Escape all dynamic strings with `escapeHtml`.

- [ ] **Step 4: Run JS tests to verify pass**

Run: `node --test tests/test_app.js tests/test_pages_bridge.js`
Expected: PASS (all tests green).

---

### Task 4: Full verification & commit

- [ ] **Step 1: Run full Python & JS test suites**

Run:
- `python -m unittest tests.test_core`
- `node --test tests/test_app.js tests/test_pages_bridge.js`
Confirm all new and existing tests pass (explicitly report the known unrelated `test_real_save_if_present` mismatch if it still occurs on this machine's live `.sl2`).

- [ ] **Step 2: Verify local save Expansion reading (read-only)**

Run: `python -c "from backend.save_parser import discover_save_files, parse_save_file; s=discover_save_files(); print(parse_save_file(s[0]['path'])['equipped']['expansion'])"`
Expected: `PULSE ARMOR` (no longer `None`).

- [ ] **Step 3: Stage only scoped files, commit, and push if requested**

Stage `backend/save_parser.py`, `backend/scoring.py`, `backend/optimizer.py`, `static/app.js`, `static/style.css`, `tests/test_core.py`, `tests/test_app.js`, and the spec/plan docs. Do not stage pre-existing untracked files in `docs/`.

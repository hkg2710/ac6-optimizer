# Mission Hidden Parts Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show on `#missionBriefCard` whether the selected mission's hidden Part Containers have all been collected, which ones are already owned, and concise English location hints for any missing containers.

**Architecture:** Store the 19 verified hidden Part Containers directly inside `data/missions.json` as `"hidden_parts": [{"name": "...", "hint": "..."}]` on the 10 missions that contain chests. Validate them in `validate_missions_catalog()` and expose them (with `kind` from `CATALOG`) in `summarize_mission()` in `backend/missions.py`. On the client, `renderMissionBrief()` in `static/app.js` computes collected status directly against `state.owned` and renders a compact status block styled in `static/style.css` — working identically across local FastAPI and static GitHub Pages (Pyodide) with no new API endpoint or file.

**Tech Stack:** Python 3 (stdlib + `unittest`), JSON catalog data, vanilla JS/HTML/CSS.

**Spec:** `docs/superpowers/specs/2026-12-24-hidden-parts-tracker-design.md`

## Global Constraints
- Part Containers only (19 total across 10 missions) — no Combat Logs, Data Logs, Arena, Training, Loghunt, or mission clear rewards.
- No new files, no new API endpoints, no new UI tabs, no dropdown badges, no `.sl2` event-flag parsing.
- English location hints only, concise (1 short line each: landmark/checkpoint + direction), hidden for already-collected parts.
- Validate every entry against `CATALOG` following the existing `validate_missions_catalog()` pattern.
- Must work cleanly with `state.owned` across `.sl2` auto-scan, `.sl2` upload, Demo/Sandbox, and Pyodide static Pages.

## Review Focus
1. **Mission with no hidden parts** (e.g. Chapter 1 or ALT mission variants): `summarize_mission()` returns `"hidden_parts": []` and `#missionBriefCard` renders no Hidden Parts block at all.
2. **All hidden parts collected** (e.g. full Sandbox inventory): `#missionBriefCard` collapses to a single compact `Hidden Parts: X/X ✓` badge with zero item rows or hints.
3. **Partial collection**: collected items show `✓ <Name> (<Kind>)` without hints; missing items show `○ <Name> (<Kind>) — <hint>`.
4. **Unit parts appearing in `rightArm`/`leftArm`/`rightBack`/`leftBack` (with or without Weapon Bay)**: `isPartOwned(name)` checks every slot array in `state.owned`, so a Unit owned on either side counts as collected.
5. **Catalog validation & XSS safety**: `validate_missions_catalog()` catches unknown part names, missing/empty hints, non-list `hidden_parts`, and duplicate part names on the same mission; `renderMissionBrief()` passes `name`, `kind`, and `hint` through `escapeHtml()`.

---

### Task 1: Backend Data, Validation & Summary (`missions.json`, `missions.py`)

**Files:**
- Modify: `data/missions.json` (add `"hidden_parts"` on the 10 missions below)
- Modify: `backend/missions.py:25-99`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `CATALOG` from `backend/stats.py` (`CATALOG.by_kind`, `CATALOG.by_kind_name`)
- Produces: `summarize_mission(mission)` now includes `"hidden_parts": list[dict[str, str]]` where each element is `{"name": str, "hint": str, "kind": str}` (using `part["Kind"]` for frame/inner parts, and `part.get("Description") or "Unit"` for `Unit` parts; `[]` when the mission has no containers).

Verified 19 Part Containers across 10 missions:
1. `ch2_infiltrate_grid_086` (4):
   - `HC-3000 WRECKER` — After entering the main building and dropping down the hole, clear the enemies and scan the back corner.
   - `CC-3000 WRECKER` — In the large smelter room, jump across the gap into the side tunnel near the MTs.
   - `AC-3000 WRECKER` — Return to the smelter pour and enter the inactive opposite opening leading to a room with a Log enemy.
   - `2C-3000 WRECKER` — Near the "Annihilate enemy MT squad" objective, follow the side ramp leading downward to a lone enemy.
2. `ch3_tunnel_sabotage` (1):
   - `IA-C01W1: NEBULA` — Inside the tunnel after Ayre warns of returning PCA forces, head left into the side room with a laser trap.
3. `ch3_survey_the_uninhabited_floating_city` (1):
   - `IA-C01G: AORTA` — After shutting down the first fog control device, check atop the cylindrical tower the flying enemy emerged from.
4. `ch3_eliminate_honest_brute` (3):
   - `WB-0010 DOUBLE TROUBLE` — From the first outdoor platform with red lasers, drop down to the lower ledge (heading 230°).
   - `BC-0600 12345` — On the large open platform with the train turntable, check the far opposite end (heading 350°).
   - `WB-0000 BAD COOK` — After crossing the green barrier and dropping inside, check the right corner of the red-laser room.
5. `ch4_underground_exploration_depth_1` (1):
   - `IA-C01L: EPHEMERA` — Halfway down the main shaft when shutters close, check the room beside the side objective switch.
6. `ch4_underground_exploration_depth_2` (2):
   - `IA-C01B: GILLS` — At the second locked bulkhead door, enter the room on the right and check before the second white tanks.
   - `IA-C01A: EPHEMERA` — Near the tunnel to the second bulkhead door, ride the catapult launcher up to the elevated ledge.
7. `ch4_underground_exploration_depth_3` (2):
   - `IA-C01F: OCELLUS` — On one of the outer struts closer to the cavern wall, guarded by MTs.
   - `IA-C01C: EPHEMERA` — On the far-right scaffolding as you enter the main cavern under turret fire.
8. `ch4_unknown_territory_survey` (1):
   - `IA-C01H: EPHEMERA` — Off to the side in the open ruined structure sector before entering the tunnel.
9. `ch4_reach_the_coral_convergence` (2): *(not in `_alt` variant)*
   - `IA-C01W3: AURORA` — From the start, hug the right edge of the map toward the ruined building cluster away from the objective.
   - `IA-C01W2: MOONLIGHT` — Down in the shallow water beneath the broken bridge, guarded by Grinder Wheels.
10. `ch5_regain_control_of_the_xylem` (2): *(NG++ exclusive)*
    - `IB-C03W3: NGI 006` — Immediately at mission start, turn left and drop down past the crawler enemies.
    - `IB-C03W4: NGI 028` — In the final interior area near the end of the mission before completing the objective.

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add `test_hidden_parts_catalog_and_summary` covering:
- `validate_missions_catalog()` returns `[]`.
- Total `hidden_parts` entries across `MISSIONS_LIST` equals `19`.
- `ch2_infiltrate_grid_086` has `4` entries with exact `name` set `{"HC-3000 WRECKER", "CC-3000 WRECKER", "AC-3000 WRECKER", "2C-3000 WRECKER"}`, non-empty `hint`, and resolved `kind` in `summarize_mission()` (`Head`/`Core`/`Arms`/`Legs`).
- `ch4_reach_the_coral_convergence_alt` and a Chapter 1 mission return `hidden_parts == []`.
- Unit part `WB-0010 DOUBLE TROUBLE` in `summarize_mission(get_mission("ch3_eliminate_honest_brute"))` resolves `kind` to `"Chainsaw"`.
- Validation catches invalid part name, empty hint, non-list `hidden_parts`, and duplicate part name on the same mission (by temporarily testing a patched copy or calling helper/mutating in `try`/`finally`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest discover -s tests -k test_hidden_parts_catalog_and_summary -v`
Expected: FAIL (`KeyError: 'hidden_parts'`).

- [ ] **Step 3: Add `hidden_parts` to `data/missions.json` and update `backend/missions.py`**

- Add the 10 verified `hidden_parts` arrays in `data/missions.json`.
- Update `summarize_mission()` in `backend/missions.py` to build `"hidden_parts"` via a tiny local lookup against `CATALOG.by_kind_name` (or `CATALOG.by_kind`) attaching `kind = p.get("Description") or p["Kind"]` for `Unit` and `p["Kind"]` otherwise.
- Update `validate_missions_catalog()` in `backend/missions.py` to validate `hidden_parts` when present: must be a `list` of dicts, each with `name` in `valid_parts`, non-empty string `hint`, and unique `name` per mission.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m unittest discover -s tests -k "test_hidden_parts_catalog_and_summary or test_missions_catalog_schema_and_coverage" -v`
Expected: PASS.

---

### Task 2: UI Rendering on `#missionBriefCard` (`static/app.js`, `static/style.css`)

**Files:**
- Modify: `static/app.js` (`renderMissionBrief`)
- Modify: `static/style.css`

**Interfaces:**
- Consumes: `mission.hidden_parts` (`Array<{name: string, hint: string, kind: string}>`) and `state.owned` (`Record<string, string[]>`)
- Produces: Hidden Parts section inside `#missionBriefCard` + small helper `isPartOwned(name)` in `static/app.js`.

- [ ] **Step 1: Add `isPartOwned(name)` and Hidden Parts rendering in `static/app.js`**

- `isPartOwned(name)`: returns `true` if `state.owned` is an object and any slot array (`Object.values(state.owned)`) includes `name`.
- In `renderMissionBrief(mission, warnings)`:
  - When `!mission.hidden_parts || !mission.hidden_parts.length`: omit block.
  - Partition items into `collected` and `missing` counts using `isPartOwned(hp.name)`.
  - When `missingCount === 0`: render a compact badge `<div class="hidden-parts-block complete"><span class="mission-chip hp-complete">Hidden Parts: X/X ✓</span></div>`.
  - When `missingCount > 0`: render heading `Hidden Parts: X/Y collected (Z missing)` and `<ul>` rows where collected items show `✓ <name> (<kind>)` (no hint) and missing items show `○ <name> (<kind>) — <hint>`, with every dynamic string escaped via `escapeHtml()`.

- [ ] **Step 2: Add minimal matching CSS in `static/style.css`**

Style `.hidden-parts-block`, `.hidden-parts-head`, `.hidden-parts-list`, `.hp-item.collected`, `.hp-item.missing`, `.hp-hint`, and `.mission-chip.hp-complete` using existing CSS variables (`--border`, `--muted`, `--ok`/`--accent`, etc.).

- [ ] **Step 3: Check JS syntax & run Python test suite**

Run: `node --check static/app.js; python -m unittest discover -s tests`
Expected: `node --check` exits 0 and full `unittest` suite passes.

- [ ] **Step 4: Quick Playwright / DOM visual smoke check (if available) or report results**

Verify with a quick Node/Playwright check (or note if unavailable) on `M12: Infiltrate Grid 086` across:
- `chapter1` demo (0/4 collected, all 4 hints shown)
- `midgame` demo (partial or 0/4)
- `full` sandbox (4/4 compact badge `Hidden Parts: 4/4 ✓`)
- Chapter 1 mission (Hidden Parts block omitted)

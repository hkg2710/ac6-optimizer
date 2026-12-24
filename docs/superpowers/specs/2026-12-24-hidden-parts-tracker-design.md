# Mission Hidden Parts Tracker — Short Design

## Intent & Why
Armored Core VI has no in-game checklist showing which hidden **Part Containers** (chests) in a mission have been looted. Players replaying missions to collect missing parts want instant visibility of whether the selected mission still has uncollected hidden parts, what is already collected, what is missing, and where to look for missing chests.

## Goals
- Store a curated `hidden_parts` list per mission in `data/missions.json` covering all hidden Part Containers across the campaign (0–4 entries per mission; missions without chests omit or leave empty).
- Each entry uses `{"name": "<exact parts_data.json Name>", "hint": "<short English location hint>"}`.
- Validate `hidden_parts` in `validate_missions_catalog()` (part exists in `CATALOG`, non-empty English `hint`, no duplicate part names on the same mission).
- Expose `hidden_parts` via `summarize_mission()` in `backend/missions.py` (no new API endpoint needed).
- Render a compact **Hidden Parts** section inside `#missionBriefCard` in `static/app.js` (+ minimal CSS in `static/style.css`):
  - Computes collected status on the client by checking `state.owned` (covers `.sl2` auto-scan, `.sl2` upload, Demo/Sandbox, and Pyodide static Pages automatically).
  - If the mission has no hidden parts: section is hidden.
  - If all hidden parts are collected: compact badge only (`Hidden Parts: X/X ✓`).
  - If any hidden part is missing: shows `Hidden Parts: X/Y collected (Z missing)` with each collected item marked `✓ <Name> (<Kind>)` and each missing item marked `○ <Name> (<Kind>) — <hint>`.
  - Include each item's `kind` (Head/Core/Arms/Legs/Booster/FCS/Generator/Unit) from `summarize_mission()` or `state.catalog` so players immediately know what slot it belongs to.
- Add unit tests in `tests/test_core.py` verifying catalog integrity (every hidden part exists, valid schema, zero duplicates) and `summarize_mission()` output.

## Non-Goals
- No Combat Log / Battle Log or Data Log tracking.
- No mission clear rewards, Loghunt rewards, Arena rewards, Training rewards, or Ending rewards (Part Containers only).
- No dropdown badges or separate "Hidden Parts" summary tab.
- No save-file event-flag parsing.

## Anti-Goals
- Guessing or hallucinating chest-to-mission mappings — every entry will be verified against authoritative AC6 container guides and exact names in `data/parts_data.json` during implementation.
- Showing noisy location hints for parts the user has already collected.
- Adding a new API route, separate JSON file, or extra UI tab for ~19 items.

## Constraints
- Reuse existing `data/missions.json`, `backend/missions.py`, `static/app.js` (`renderMissionBrief`), `static/style.css`, and `state.owned` — works identically in both local FastAPI and static GitHub Pages (Pyodide) modes.
- English hints matching the rest of the app UI.
- Follow existing `validate_missions_catalog()` convention for `required_weapons` and `clue_parts`.

## Approaches Considered
1. **`hidden_parts` inside `data/missions.json` + client check against `state.owned` (Chosen):** zero new files or endpoints, reuses `validate_missions_catalog()` and `summarize_mission()`, works automatically across `.sl2`, Demo, and Pyodide.
2. **Separate `data/hidden_parts.json` + dedicated API endpoint:** rejected — unnecessary extra file/endpoint for ~19 Part Containers when logs are out of scope.
3. **Decode chest event flags from `.sl2`:** rejected — hidden Part Containers are the sole source for those parts, so checking `state.owned` is already exact and avoids fragile save offsets.

## Decided Design
- `data/missions.json`: add `"hidden_parts": [{"name": "...", "hint": "..."}]` on each mission that contains Part Containers (verify exact chest count and mission mappings — including NG++ exclusive `Regain Control of the Xylem` — before writing data).
- `backend/missions.py`:
  - `summarize_mission()`: include `"hidden_parts"` as a list of `{"name", "hint", "kind"}` (using `CATALOG` to attach `kind`, defaulting to `[]` if absent).
  - `validate_missions_catalog()`: validate every `hidden_parts` entry is a dict with a valid `CATALOG` part name, non-empty string `hint`, and no duplicates across the same mission.
- `static/app.js`:
  - Helper checks whether a part name exists in any slot array of `state.owned`.
  - `renderMissionBrief()` renders the Hidden Parts status block (hidden when empty, compact `X/X ✓` chip when complete, checklist with hints only on missing items otherwise).
  - Also re-render `#missionBriefCard` when owned parts change (save rescan/upload/demo switch already triggers `runOptimize()`, which calls `renderMissionBrief()`).
- `static/style.css`: minimal styles matching existing `.mission-brief-*` and `.mission-chip` palette.

## Left to the Builder
- Exact wording and length of each concise English chest hint (1 short line each, mentioning checkpoint/landmark + direction).
- Whether `kind` label for `Unit` parts uses `"Weapon"`/`"Unit"` or the part's `Description` (e.g. `Chainsaw`, `Coral Shield`).
- Exact CSS spacing/colors matching existing theme variables.

# Design: Current Build Score Breakdown & Save Expansion Fix

**Date:** 2027-01-02  
**Size:** Small change

## Intent & Why

Users loading a real `AC60000.sl2` save (or Demo preset) see qualitative notes in **Current Build Diagnosis**, but not the score that `backend/optimizer.py` already computes for `baseline` — nor which stat category gains or loses points against the top recommendation. Separately, the save parser never reads the equipped Core Expansion slot, so `expansion` always displays as `(NOTHING)`.

## Goals

1. **Fix equipped Expansion parsing** in `backend/save_parser.py` by mapping `EquipData` offset `0x118` to the four AC6 Expansion IDs (`75000000`–`75030000`).
2. **Expose `score_breakdown`** from `backend/scoring.py` (computed via a single shared helper with `score_build` so the total can never drift) covering `ap`, `stability`, `speed`, `en`, `stagger`, `damage`, `adjustments`, `empty_penalty`, `required_bonus`, and `total` — attached to `baseline` in `backend/optimizer.py`.
3. **Render the score and breakdown inside `Current Build Diagnosis`** (`#baselineAnalysis`) in `static/app.js` / `static/style.css`, including delta vs. Top #1, invalid-build badge when `baseline.score` is `null`, and the equipped Expansion name.

## Non-Goals

- No manual 12-slot sandbox editor or separate `/api/score` endpoint (not requested; avoids unnecessary changes to `backend/main.py` and `pages/pyodide-bridge.js`).
- No change to `score_build` weights, ranking order, or `data/id_map.json` / `data/parts_data.json`.
- No investigation or fix of the pre-existing `test_real_save_if_present` AP mismatch (`9650 != 9130`).

## Anti-Goals

- Must not duplicate scoring formulas between `score_build` and the breakdown helper.
- Must not break existing `optimize_builds` return fields or tests when `baseline` is `None` or invalid.

## Constraints

- Must work identically in FastAPI local server and static GitHub Pages (Pyodide) — reusing the existing `optimize` response payload achieves this with zero bridge changes.
- Expansion IDs come strictly from the verified table in `scripts/build_arena_data.py` (`75000000`: `ASSAULT ARMOR`, `75010000`: `PULSE ARMOR`, `75020000`: `PULSE PROTECTION`, `75030000`: `TERMINAL ARMOR`).

## Approaches Considered

- **Approach A (UI-only score + save fix):** Show existing `res.baseline.score` and delta vs. #1, plus fix `0x118`. Smaller diff, but gives no visibility into *why* the current build scores lower or higher.
- **Approach B (Selected — Shared `score_breakdown` + UI + save fix):** Extract a shared internal scoring calculation in `backend/scoring.py` returning both the total score and per-category breakdown, attach `score_breakdown` to `baseline` in `backend/optimizer.py`, render it in `#baselineAnalysis`, and fix `0x118` in `backend/save_parser.py`. Zero new endpoints, zero formula drift.

## Design

### 1. Save Parser (`backend/save_parser.py`)
- Add `EXPANSION_IDS` constant (`75000000`–`75030000`).
- Append `("expansion", 0x118, EXPANSION_IDS)` to `EQ_SLOT_OFFSETS` (note: keep `0xFFFFFFFF` / `0` / `UNIT_NONE_SENTINELS` mapping to `None`).
- Do not add `Expansion` to inventory loop (expansions live in `OsReinforce`, already decoded into `os_tuning["expansions"]`).

### 2. Scoring Breakdown (`backend/scoring.py` & `backend/optimizer.py`)
- Extract `_score_components(stats, weights, preset_id, archetype_id, mission, use_mission_preset)` returning `(total, breakdown)` where each category (`ap`, `stability`, `speed`, `en`, `stagger`, `damage`) is scaled to `0–100+` (`round(s_cat * 100, 1)`) so users can read them on the same scale as the total score, plus `weights` (effective weights used, with `en = 0` on Infinite EN missions), `weighted_raw`, `adjustments` (`round(adj * 100, 1)`), `empty_penalty` (`round(-empty_penalty * 100, 1)`), and `total`.
- Keep `score_build(...)` returning the exact same `float` (`round((raw + adj - empty_penalty) * 100.0, 2)`).
- In `backend/optimizer.py` `optimize_builds`, when `baseline_stats["valid"]` is `True`, attach `"score_breakdown"` (including `"required_bonus"` if non-zero, and `"total": base_sc`) to `baseline`. When invalid, set `"score": None` and `"score_breakdown": None`.

### 3. UI (`static/app.js` & `static/style.css`)
- In `#baselineAnalysis` header: show `Score <X>` badge and delta vs. `res.builds[0].score` (or `Invalid build` warning badge if `res.baseline.score === null`).
- In the subtitle line: append `• Expansion: <name or (NOTHING)>`.
- Render a compact 6-column breakdown strip (`AP`, `Stab`, `Speed`, `EN`, `Stagger`, `Dmg`) plus a subtle `Adjustments: +/-X` chip (and `Required weapon: +X` / `Empty slots: -X` only when non-zero). Reuse existing theme variables (`--accent`, `--border`, etc.) with minimal CSS in `static/style.css`.

### 4. Tests
- `tests/test_core.py`:
  - Unit test verifying `parse_save_bytes` reads `expansion` from offset `0x118` for valid IDs (`75010000` -> `PULSE ARMOR`) and `0xFFFFFFFF` -> `None`.
  - Unit test verifying `score_build_breakdown` matches `score_build` exactly and exposes all 6 category keys + adjustments/empty penalty, and `optimize_builds` includes `baseline.score_breakdown`.
- `tests/test_app.js`:
  - Test rendering `#baselineAnalysis` with valid `baseline.score` + `score_breakdown` (verifying score badge, delta vs #1, expansion label, and breakdown values) and invalid `baseline.score === null`.

## Left to the Builder

- Exact CSS class names and compact mobile wrapping for the 6-cell breakdown strip (matching existing `static/style.css` design tokens).
- Whether to share a tiny helper for rendering the delta badge.

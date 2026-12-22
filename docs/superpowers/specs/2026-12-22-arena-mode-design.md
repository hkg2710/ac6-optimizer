# Arena Mode Support — Design Spec

Date: 2026-12-22
Status: Ready for user approval (builder check resolved)

## Intent & Why

The user just unlocked Arena mode in *Armored Core VI: Fires of Rubicon* and wants the app to support optimizing builds for **every individual Arena match** — not just campaign missions. The user asked for a complete feature ("đầy đủ tất cả mọi thứ"), grounded in real game data rather than rough approximations, and exported `param/ArenaParam.param` (along with `param/NpcArenaGameEffectParam.param` and `param/UnlockParam_NpAcArena.param`) to make exact extraction possible.

## Goals

1. **Complete 41-fight Arena catalog (`data/arena.json`)** extracted from `param/ArenaParam.param` + `param/CharaInitParam.param` + `param/NpcParam.param` + `param/MissionParam.param` (with `data/id_map.json` and `data/parts_data.json`):
   - **29 standard Records fights** (`category = 0`, IDs `100..128`, `rankIconID = 29..1`, Ranks 29/F → 01/S).
   - **12 Analysis fights** (`category = 10`, IDs `200..211`, `rankIconID = 101..112`, NG+/NG++ ALLMIND Integration subjects).
   - Per fight: `arena_id`, `category` (`"records"` | `"analysis"`), `rank_number`, `rank_label` (e.g. `"29/F"`, `"01/S"`, `"α-1"` / `"Δ-3"`), `pilot_name`, `ac_name`, `mission_param_id` (`9400..9416`), `first_reward_cash`, `rematch_reward_cash`, `first_reward_os_exp`, `rematch_reward_os_exp`, full **12-slot enemy loadout** (plus `loadout_source`: `"param"` when verified directly from `CharaInitParam.param` or `"curated"` when overriding empty/placeholder/duplicate `CharaInitParam` rows, and any unmapped/NPC-only ID flagged explicitly rather than silently dropped), **enemy AC stats** computed via `calc_ac_stats()` (AP, Stability, Boost/QB Speed, Weight, Leg Type, effective AP vs Kinetic/Energy/Explosive, Expansion), and a **1v1 tactical profile** (weights, `preset_base`, `defense_bias`, `enemy_defense_weakness` across Kinetic/Energy/Explosive, `enemy_en_resist`, `preferred_archetypes`, threat flags such as `has_shield`, `is_tank`, `is_tetra`, `is_aerial`, `is_melee_rush`, `is_close_range`, `tactical_summary`).
2. **Reproducible extraction script (`scripts/build_arena_data.py` or `backend/` helper? — left to builder, recommend `scripts/build_arena_data.py`)** that parses `ArenaParam.param`, `CharaInitParam.param`, and `xml/*.xml` directly so `data/arena.json` is auditable and regenerable.
3. **Read-only save progress decoding (`NpcArena` section in `AC60000.sl2`)**:
   - Verified on real local save: `NpcArena` payload is `<I` count followed by `count` × `<I` cleared `ArenaParam` row IDs (e.g., `count = 4`, `[100, 101, 102, 103]`).
   - Return `arena_progress` alongside `mission_progress` from `/api/saves/load`, `/api/saves/upload`, and `/api/demo/{demo_id}`: cleared Arena IDs, counts (`records_cleared / 29`, `analysis_cleared / 12`), `recommended_arena_id` (next uncleared fight in order), and quick `candidate_arena_ids`.
   - Handle missing/malformed/truncated `NpcArena` sections gracefully (fall back to `arena_id = 100` with low-confidence note).
4. **Dedicated 1v1 Arena optimization & counter-scoring**:
   - Separate from long-mission attrition rules: **do not** apply long-mission `lowAmmoCount` or `aoe_bonus` penalties/bonuses.
   - Add `kineticWeaponRatio` and `explosiveWeaponRatio` alongside existing `enWeaponRatio` in `backend/stats.py` (minimal ~5-line addition; Campaign scoring behavior stays unchanged).
   - Derive `defense_bias` (`kinetic` / `energy` / `explosive` summing to `1.0`) from the opponent's actual equipped weapons (not hardcoded guesses).
   - Derive enemy defense-weakness bias across **all three** damage types (Kinetic / Energy / Explosive) from the opponent's actual `effectiveAP` in each category (computed by `calc_ac_stats()`), so Arena scoring favors whichever damage type the opponent resists least.
   - Apply targeted 1v1 counter-scoring:
     - Opponent carries a shield (`shieldCount >= 1`) or `PULSE ARMOR` / `PULSE PROTECTION` → boost `PAInterference` / `pulse_breaker` / `ASSAULT ARMOR` modestly (scaled sensibly so non-shield-specific stagger+punish builds remain viable).
     - Opponent is Tank / heavy slow target → favor high stagger/DPS/mobility/vertical pressure (do not penalize fast builds).
     - Opponent is fast/lightweight/aerial (e.g. Reverse-Joint, Tetrapod hover, high boost speed) → favor tracking/mobility/reliable stagger.
     - Opponent is close-range rush / melee → favor stability/AP/counter-stagger without letting immobile builds auto-win on ranged-only assumptions.
   - Keep full compatibility with existing constraints: owned parts, locks, excludes, leg type filters, target archetype override, `use_mission_preset` (equivalent `use_arena_preset` toggle / manual preset override), custom weight sliders, and Upgrades / Dream Build endpoint.
5. **Clean UI integration with `Campaign | Arena` mode switcher**:
   - Add a compact **`Campaign | Arena`** segmented toggle at the top of the existing left-sidebar Mission panel (keeps sidebar compact).
   - In **Arena** mode:
     - Dropdown grouped into **Records (29/F → 01/S)** and **Analysis (NG+/NG++)**, showing cleared checkmark/status from `AC60000.sl2`.
     - Status badge & quick candidate pills (next uncleared Arena fight + nearby ranks), plus "From Save" button.
     - **Arena Brief Card** in the main workspace replacing the Mission Brief Card: Rank & Pilot/AC name, Category badge, COAM reward (first / rematch), full **12-slot opponent loadout**, key computed enemy stats (AP, Stability, Speed, Leg Type, Expansion, lowest resistance K/E/X), tactical counter summary, and clickable recommended-archetype filter pills (matching Mission Brief UX).
   - Existing **Campaign** mode behavior stays unchanged.
6. **Tests & validation**:
   - `validate_arena_catalog()` ensuring all 41 fights have valid IDs, rewards, archetypes, presets, `defense_bias` summing to `~1.0`, and known parts (with explicit allowlist for any verified NPC-only/bare-fist ID such as `5006600` on `id=109`).
   - Unit tests for `NpcArena` binary parsing (valid, empty, missing, truncated/corrupted).
   - Unit tests for Arena API endpoints (`/api/meta`, `/api/optimize`, `/api/upgrades` with `arena_id`, and mutually-exclusive validation if both `mission_id` and `arena_id` are sent or clear precedence rule).
   - Unit tests proving Arena scoring ignores long-mission ammo/AoE penalties and responds to opponent loadout (e.g. shield opponent boosts PA weapons).
   - Node unit tests (`tests/test_app.js`) for any new JS helper logic if extracted.

## Non-Goals

- Modifying `AC60000.sl2` or writing anything back to the save file (read-only invariant remains absolute).
- Online/PvP Ranked Arena matchmaking or leaderboard integration.
- Simulating real-time Arena AI behavior trees (`NpcThinkParam`) or frame-by-frame damage race simulations.
- Merging Arena entries into `data/missions.json` (that would break existing campaign invariants in `tests/test_core.py`).
- Extracting FMG text files from game archives (user does not need to export `msg` files; official pilot/AC/rank display names are mapped once into `data/arena.json` and cross-checked against each row's exact loadout & rewards).

## Anti-Goals

- Breaking any existing Campaign mode test, mission dropdown behavior, or `missions.json` schema (`chapter == {1..5}`, `ng_cycle == {"NG", "NG+", "NG++"}`).
- Silently inventing fake weapon names for unmapped NPC IDs (e.g., `5006600` on `id=109`) or silently dropping enemies whose `CharaInitParam` lacks shoulder weapons (`id=200`, `id=211`) without surfacing an honest note.
- Double-stacking mission/arena bonuses when the user manually picks a different preset (`use_mission_preset=False`).

## Constraints & Verified Findings

- **Verified param files in repo:**
  - `param/ArenaParam.param`: `xml_sz = 96`, `real_sz = 96`, **42 rows** (`id = 0` dummy + `100..128` Records + `200..211` Analysis = **41 fights**).
  - `param/CharaInitParam.param`: `xml_sz = 404`, `real_sz = 404`, **802 rows**. All **41/41** `ranker_chrInitParamID` values join cleanly.
  - `param/UnlockParam_NpAcArena.param`: **41 rows**, IDs `100..211`.
  - `param/MissionParam.param`: contains all referenced Arena map IDs `9400..9416`.
- **Verified `CharaInitParam` → 12-slot mapping:**
  - `equip_Wep_Right` → `rightArm`, `equip_Wep_Left` → `leftArm`, `equip_Bolt` → `rightBack`, `equip_Arrow` → `leftBack`, `equip_Helm` → `head`, `equip_Armer` → `core`, `equip_Gaunt` → `arms`, `equip_Leg` → `legs`, `equip_Booster_Main` → `booster`, `equip_Generator` → `generator`, `equip_Fcs` → `fcs`, `equip_AssaultDrive` → `expansion` (unique values: `-1, 75000000, 75010000, 75020000, 75030000` — map directly to the 4 Core Expansions or `None`, verified during build).
- **Verified anomalies in `param/CharaInitParam.param` (confirmed via builder check + raw byte check):**
  - `param/AccountParam.param` (181 rows) only stores `nameTextID`/`emblemImageID`, `NpcEquipPartsParam.param` (137 rows) is for non-AC enemies/bosses, and `NpcPartsParam.param` (110 rows) is for destructible parts — no other `.param` table in `regulation.bin` stores 12-slot Arena AC presets.
  - Across the 41 Arena rows, `CharaInitParam.param` only contains **29 unique** 12-slot loadouts:
    - `arena_id = 201` (`12600000`) and `202` (`12700000`) have `-1` in all 12 slots.
    - 14 rows share generic `EL-PW-00 VIENTO` + `Vvc-770LB` placeholders (`[101, 105, 125]` BASHO empty backs; `[102, 106, 117, 122, 124, 126, 204]` identical ALBA + `VIENTO` + `Vvc-770LB` + `Vvc-703PM` + `TRUENO`; `[200, 211]` EPHEMERA empty backs; `108` FORTALEZA & `116` FIRMEZA empty backs).
    - `[100, 205]` and `[203, 206]` are identical 12-slot duplicates; `114` (`10200000`) has only `44-141 JVLN ALPHA`; `109` (`10800000`) has `equip_Wep_Left = 5006600` (not in `EquipParamWeapon.param` or `data/id_map.json`).
  - Therefore `param/ArenaParam.param` is authoritative for **all 41 IDs, categories, rank numbers, `missionParamID`, rewards, and `NpcArena` save matching**, while `scripts/build_arena_data.py` applies a **verified curated override map** of real in-game Arena 12-slot loadouts (and Core Expansions) for empty, placeholder, duplicate, or NPC-mismapped rows (marking `loadout_source: "curated"` vs `"param"`).
- **Verified `equip_AssaultDrive` gap:** `data/id_map.json` has no `Expansion` section and `param/EquipParamAccessory.param` does not contain `75000000..75030000` (`75000000`: 30 rows, `75010000`: 5 rows, `75020000`: 1 row, `75030000`: 1 row, `-1`: 4 rows). Verified against known vanilla Arena builds (e.g., `103` Nosaac, `104` Maeterlinck, `128` Freud, `210` HAL 826) inside `scripts/build_arena_data.py` and documented clearly.
- **Verified `NpcArena` save section format:**
  - Local `AC60000.sl2` contains section `"NpcArena"` of 20 bytes: `04 00 00 00 64 00 00 00 65 00 00 00 66 00 00 00 67 00 00 00` (`count = 4`, cleared IDs `[100, 101, 102, 103]`).
- **Existing test invariants:** `tests/test_core.py` asserts `len(MISSIONS_LIST) >= 55`, `{m["chapter"] for m in MISSIONS_LIST} == {1, 2, 3, 4, 5}`, and `{m["ng_cycle"] for m in MISSIONS_LIST} == {"NG", "NG+", "NG++"}`.
- **No external dependencies added:** Standard library (`xml.etree.ElementTree`, `struct`, `json`) + existing FastAPI/Pydantic/cryptography stack.

## Approaches

- **Approach A (Chosen by user): Extract exact data from `param/ArenaParam.param` + `param/CharaInitParam.param` + `param/NpcParam.param` into a separate `data/arena.json`.**
  - *Trade-off:* Requires a one-time extraction script (and `ArenaParam.param`, which the user already exported), but guarantees 100% accurate rewards, loadouts, enemy stats, and exact `NpcArena` save ID matching.
- **Approach B (Rejected): Manually build `data/arena.json` from wiki/community data without `ArenaParam.param`.**
  - *Trade-off:* No param parsing script needed, but slower to verify, error-prone against patch 1.09 stats, and cannot guarantee exact `NpcArena` ID mapping.
- **Dropped option: Merge Arena entries into `data/missions.json`.**
  - *Why dropped:* Violates existing `tests/test_core.py` campaign invariants and mixes 1v1 duels with chapter/mission progression and shop unlock filters.

## Key Design Decisions

### User-decided
- Full per-match Arena optimization (Approach A), including opponent loadouts, stats, rewards, save progress, and 1v1 counter-scoring.
- Exported `param/ArenaParam.param`, `param/NpcArenaGameEffectParam.param`, `param/UnlockParam_NpAcArena.param`, `param/AccountParam.param`, `param/NpcEquipPartsParam.param`, and `param/NpcPartsParam.param` provided in `param/`.
- Add `kineticWeaponRatio` & `explosiveWeaponRatio` in `backend/stats.py` and score all three damage-type weaknesses (Kinetic / Energy / Explosive) for Arena (Campaign unchanged).
- Verify and document `equip_AssaultDrive` (`75000000..75030000`) against real in-game Arena Core Expansions.

### Design calls (author proposals for user confirmation)
- **Keep `data/arena.json` + `backend/arena.py` separate from `data/missions.json` + `backend/missions.py`** to keep existing campaign invariants untouched.
- **Curated in-game Arena loadout override map inside `scripts/build_arena_data.py`** for the empty/placeholder/duplicate/unmapped `CharaInitParam.param` rows (`201`, `202`, `109`, the 14 `VIENTO` placeholders, and duplicates), keeping `ArenaParam.param` authoritative for IDs/ranks/rewards and tagging each row's `loadout_source` (`"param"` vs `"curated"`).
- **Reuse existing `OptimizeRequest` / `UpgradesRequest` and `score_build()`** by adding an optional `arena_id: str | None = None` field (and `arena` / `arena_warnings` in responses). If both `arena_id` and `mission_id` are ever supplied, return a clear `400` validation error (avoiding ambiguous precedence).
- **Normalize Arena context into the same internal profile contract used by `scoring.py`** (with `is_arena: True`, `length: "duel"`, `ammo_importance: "none"`, `aoe_bonus: 0.0`, computed `defense_bias`, computed `enemy_defense_weakness` across Kinetic/Energy/Explosive, `enemy_en_resist`, threat flags, and `preferred_archetypes`) so `optimizer.py` and `upgrades.py` need minimal branching instead of duplicating the whole optimizer loop.
- **UI switcher `Campaign | Arena` inside the existing Mission panel**, reusing existing styling (`mission-brief-card`, `arch-pill`, `candidate-pill`, `mission-badge`). No new tab needed.
- **Pilot / AC / Rank display names** cross-checked from official *Armored Core VI* Arena lists against exact `CharaInitParam` loadouts and `firstReward_cash`, since `regulation.bin` only contains `rankTextID`.
- **Map `equip_AssaultDrive` IDs (`75000000..75030000`)** by verifying against the known loadouts of Arena rankers (e.g. `128` Freud, `210` HAL 826) and documenting the verified mapping right inside the extraction script.
- **Demo mode `arena_progress`:** return `detection_mode: "demo"` with 0 cleared and `recommended_arena_id: "arena_100"` (or first fight) so Arena mode works cleanly without a `.sl2` file.
- **Auto-watch / save reload behavior:** stay on the user's current `Campaign | Arena` mode when `.sl2` auto-refreshes; only auto-advance the selected Arena match if the user is in `auto` selection mode (matching Campaign behavior).
- **OST Chips display:** include `first_reward_os_exp` / `rematch_reward_os_exp` in the schema if nonzero (note `ArenaParam.param` showed `0` for `firstReward_osExp` on all 41 rows — OST Chips are likely awarded via `UnlockParam`/event script or separate table; display only verified nonzero fields rather than hardcoding unverified numbers).

## Left to the Builder

- Exact placement/factor tuning of the 1v1 counter-scoring bonuses within `backend/scoring.py` (keep them modest and verified by unit tests against concrete opponent archetypes, matching the repo's existing style).
- Exact HTML/CSS class names and layout polish for the Arena Brief Card and opponent 12-slot loadout grid (matching existing dark-slate theme in `static/style.css`).
- Whether `scripts/build_arena_data.py` is run manually once to commit `data/arena.json` (recommended — keeps runtime fast with zero XML parsing at startup) vs imported at runtime.
- Exact handling of `arena_progress` candidate pill count (3–4 nearby/uncleared fights, matching `candidate_mission_ids`).

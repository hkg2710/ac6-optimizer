# AC6 Build Optimizer

A web app for **Armored Core VI: Fires of Rubicon** (PC Steam) — available both **online in your browser** via GitHub Pages (Pyodide WebAssembly, zero install) and as a **local desktop web app**. It reads your `AC60000.sl2` save file in **read-only mode**, detects every part you own, recalculates AC stats using **patch 1.09** formulas, and recommends **Top 5 distinct PvE builds** (tailored to your Campaign mission or Arena opponent) with a direct comparison against your equipped AC.

**Live Web App (GitHub Pages):** https://hkg2710.github.io/ac6-optimizer/
**Nexus Mods:** https://www.nexusmods.com/armoredcore6firesofrubicon/mods/411

> **EAC / Online Safety & Privacy:** The app only decrypts `USER_DATA000` in memory to read owned parts, equipped build, and progression flags. On GitHub Pages, everything runs **100% client-side in your browser** (via Pyodide + Web Crypto) — your `.sl2` file never leaves your computer. **It never writes to or modifies your save file.**

---

## Features

- **Read-Only `AC60000.sl2` Save Parser**
  - **Browser (GitHub Pages):** Upload `.sl2` client-side via Pyodide + Web Crypto (`AES-128-CBC` + `MD5`, zero network upload). On Chrome/Edge, click **Watch .sl2** to auto-refresh via the File System Access API when the game saves (Firefox/Safari fall back to **Pick .sl2** / **Upload .sl2**).
  - **Local (Windows):** Auto-scans `%APPDATA%\ArmoredCore6\<SteamID>\AC60000.sl2` and watches for changes automatically.
  - Decrypts `BND4` / AES-128-CBC and verifies the MD5 checksum; tracks Right/Left hand ownership separately (`R-Arm`, `L-Arm`, `R-Back`, `L-Back`).
  - Local server binds to `127.0.0.1:8765`, with no permissive CORS, and only reads auto-discovered paths inside the default AC6 Steam directory.
- **Demo / Sandbox Mode**: Try the tool without a save file using 3 inventory presets: `Early Game (Chapter 1)`, `Mid Game (Chapter 3-4)`, and `Full 231 Parts`.
- **Campaign & Arena Build Advisor**: Covers all 59 campaign missions (NG, NG+, and NG++) with exact `MissionParam` save IDs, base COAM rewards, S-Rank thresholds, 43/43 boss `enemy_en_resist` profiles (with weak-spot/phase caveat), plus Arena opponent profiles and clickable recommended-archetype filter pills.
- **Current Build Diagnosis**: Identifies your current archetype, synergy strengths, owned FCS parts, and common build pitfalls (75k–80k deadweight zone with exact kg delta, Firing Stance locks with Tetrapod hover caveat, `MissileLockCorrection` & `ChargeTime`/`FullChg*` scaling, `enChargeSupplyEff` trap, Coral defense-ignore & `Burn`/`Shock` status effects, 7-shield mechanics, booster `QBReloadIdealWeight` traps, Core/Head `SupplyAdj`/`Scan`/`SystemRecovery` traps, etc.).
- **Direct-Fire Pairing & Top 5 Diversity**: Weights direct-fire guns above auto-locking missiles for FCS synergy, rewards akimbo handguns/shotguns/MGs, flags mismatched primary arm ranges, and diversifies Top 5 builds across both archetypes and weapon sets.
- **5 PvE Presets**:
  - **Auto PvE Analysis** (`pve_auto`, default): scans your inventory and locks across strong PvE archetypes (`melee_rush`, `mid_kinetic`, `energy_spec`, `tetra_artillery`, `missile_kite`, `tank_juggernaut`, `pulse_breaker`).
  - **Boss / S-Rank** (`pve_boss`): prioritizes fast Stagger buildup, Direct Hit / Melee punish, and mobility (`ASSAULT ARMOR`).
  - **Mission / All-Rounder** (`pve_mission`): balances AP, sustained DPS, ammo/AoE clear, and smooth EN regen (`PULSE ARMOR`).
  - **Tank / Brute-Force** (`pve_tank`): maximizes AP, Stability, and Tank load limits (`TERMINAL ARMOR`).
  - **Shield Breaker (Pulse)** (`pve_shield`): prioritizes high `PA Interference` weapons for Balteus and shielded bosses (`ASSAULT ARMOR`).
- **Custom Weights, Target Archetype & Hard Constraints**:
  - Sliders for `AP`, `Speed`, `Stagger`, `Damage`, `EN`, and `Stability`, plus an optional **Target Archetype** filter dropdown (synced with Mission Brief archetype pills).
  - Lock any of the 12 slots, filter allowed leg types (`Bipedal`, `Reverse-Joint`, `Tetrapod`, `Tank`), and exclude specific parts.
  - Enforces legal builds: no `Overburdened`, `Arms Overburdened`, or `EN Shortfall`.
  - Handles `Tank` legs (no separate booster) and **Weapon Bay** rules (prevents duplicating the same weapon on arm and shoulder of the same side).
- **OS Tuning**: Automatically decodes the 80-byte `OsReinforce` section (`<20I`, ID-ascending `OsReinforce.param` order) into damage sliders (`Kinetic`, `Explosive`, `Energy`, `Melee`, `Direct Hit`), `ACS Mitigation`, `Weapon Bay`, and unlocked `Core Expansions` (with safe manual fallback if format differs; local manual overrides stay in `localStorage`).
- **Worthwhile Upgrades Tab**: Surfaces **Quick 1-Part Fixes (Already Owned)** alongside single-slot shop swaps and capped 2-part combo upgrades (`Core + Generator` and symmetric akimbo `R-Arm + L-Arm`) with patch 1.09 **COAM prices**, **shop unlock chapter filters** (`≤ Ch.1..Ch.5`), and **value sorting (`Score / 100k COAM`)**, plus a **Dream Build (Full 231 parts)** with missing parts listed.
- **Compare & Export**: Compare any selected build against your **Current Build** or another build in **Top 5**, and copy a Markdown summary with **Copy Build**.

---

## Installation & Running

### Option A: Use Online (No Install)
Open **https://hkg2710.github.io/ac6-optimizer/** directly in your browser. Wait a few seconds on the first visit for Pyodide (Python WebAssembly) to load and cache, then pick a Demo preset, click **Upload .sl2**, or use **Watch .sl2** (Chrome/Edge) for auto-refresh.

### Option B: Run Locally (Adds Automatic `%APPDATA%` Save Scanning)

#### Requirements
- Windows for automatic Steam save detection (manual `.sl2` upload and Demo mode work cross-platform).
- Python **3.10+** (tested on Python 3.12+ / 3.14).

#### Install Dependencies
```bash
git clone https://github.com/hkg2710/ac6-optimizer.git
cd ac6-optimizer
python -m pip install -r requirements.txt
```

#### Start the App
- **Quick start (Windows):** double-click [`start.bat`](start.bat) (waits for port `8765` before opening your browser; if port `8765` is busy, run manually with a different `--port`).
- **Manual:**
  ```bash
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
  ```
  Then open `http://127.0.0.1:8765` in your browser.

### Building the Static GitHub Pages Bundle
```bash
python scripts/build_pages.py
```
This outputs a self-contained static bundle to `dist/` (deployed automatically by `.github/workflows/pages.yml` on push to `main`).

---

## Project Structure

```text
ac6-optimizer/
├── .github/workflows/
│   ├── pages.yml        # GitHub Pages build & deploy workflow
│   └── test.yml         # CI unit tests & Playwright E2E smoke test
├── backend/
│   ├── arena.py         # Arena opponent catalog loader and validation
│   ├── core_api.py      # Stdlib-only API layer shared by FastAPI & Pyodide
│   ├── main.py          # FastAPI local server & HTTP routes
│   ├── missions.py      # Mission tactical catalog loader and validation
│   ├── optimizer.py     # Beam search (weapons) + coordinate ascent (frame/inner)
│   ├── save_parser.py   # Read-only AC60000.sl2 parser (BND4 + AES-128-CBC + MD5)
│   ├── scoring.py       # Presets, archetypes, PvE scoring, and explanations
│   ├── stats.py         # 231-part catalog & patch 1.09 AC stat/diagnosis formulas
│   └── upgrades.py      # Single-slot/combo shop upgrades & Dream Build analysis
├── data/
│   ├── arena.json       # Arena opponent profiles
│   ├── id_map.json      # Internal part ID -> part name mapping (227/227 non-expansion parts)
│   ├── missions.json    # 59-mission tactical profiles (NG / NG+ / NG++)
│   └── parts_data.json  # Patch 1.09 stats for 231 parts
├── pages/
│   ├── py-worker.js     # Pyodide Web Worker + Web Crypto raw AES-128-CBC decryptor
│   └── pyodide-bridge.js # Same-origin /api/* fetch interceptor for GitHub Pages
├── scripts/
│   ├── build_arena_data.py      # Extracts arena.json from game regulation data
│   ├── build_nexus_package.py   # Builds clean Nexus Mods source zip
│   ├── build_pages.py           # Assembles static dist/ bundle for GitHub Pages
│   └── capture_nexus_screenshots.py # Captures Demo screenshots (strips APPDATA)
├── static/
│   ├── app.js           # Client state, API calls, save auto-watch, build comparison UI
│   ├── index.html       # Web UI layout
│   └── style.css        # Dark-slate theme
├── tests/
│   ├── test_app.js      # Node unit tests for UI helpers & state logic
│   ├── test_core.py     # Unit & integration tests (formulas, optimizer, missions, arena, SL2/OS parser, API)
│   ├── test_e2e_smoke.py # Headless Chromium Playwright E2E test (local FastAPI)
│   ├── test_pages_bridge.js # Node tests for Web Crypto AES-CBC & /api fetch bridge
│   └── test_pages_e2e.py # Headless Chromium Playwright E2E test (Pyodide Pages bundle)
├── CONTRIBUTING.md
├── LICENSE
├── requirements.txt
├── requirements-dev.txt
└── start.bat
```

## Main API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/meta` | `GET` | Returns PvE presets, leg types, minimal part catalog, mission profiles, and demo presets. |
| `/api/saves/load` | `GET` | Reads `AC60000.sl2` inside the default AC6 Steam directory (rejects outside paths with `403`). |
| `/api/saves/check` | `GET` | Checks `mtime`/`size` of the discovered save so the UI can auto-refresh. |
| `/api/saves/upload` | `POST` | Uploads and parses a `.sl2` file strictly in memory (100 MB limit). |
| `/api/demo/{demo_id}` | `GET` | Loads Demo/Sandbox inventory (`chapter1`, `midgame`, `full`). |
| `/api/optimize` | `POST` | Returns Top `k` (1–10) distinct legal builds with explanations, mission brief, and baseline comparison. |
| `/api/upgrades` | `POST` | Suggests single-part unowned upgrades plus a full-catalog Dream Build. |

## Running Tests

```bash
node --test tests/test_app.js tests/test_pages_bridge.js
python -m unittest tests/test_core.py -v
```

Optional Playwright E2E smoke tests (`test_e2e_smoke.py` runs automatically as the `e2e` job in GitHub Actions; `test_pages_e2e.py` loads Pyodide from jsDelivr to verify the built `dist/` bundle under `/ac6-optimizer/`):

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/test_e2e_smoke.py
python tests/test_pages_e2e.py
```

The test suite covers patch 1.09 formulas, `MissileLockCorrection` & `ChargeTime`/`FullChg*` scaling, Tank/booster/shield/head/core diagnostics, `EN Shortfall`/`Overburdened`, `EnergyFirearmSpec` exclusions, `OsReinforce` auto-decoding & edge cases, synthetic encrypted `.sl2` / truncated `BND4` parsing, mission progression inference, mission catalog schema validation, `Weapon Bay` rules, lock/exclude handling, owned 1-part swaps, shop upgrade analysis, and API validation.

---

## Known Limitations

- **OS Tuning `energy` vs `explosive` slot verification**: `OsReinforce` indices `[0]=kinetic`, `[5]=mitigation`, `[9]=repair_kits`, `[12]=ASSAULT ARMOR`, `[13]=PULSE ARMOR`, `[14]=PULSE PROTECTION`, `[16]=boost_kick`, and `[18]=weapon_bay` are verified on a real `AC60000.sl2` save + in-game OS Tuning UI. Indices `[1]=20 (energy)` and `[2]=30 (explosive)` follow `OsReinforce.param` ID/`textId` order and have not yet been verified via a live save diff.
- **Post-1.05 `PAInterference` proxy**: `parts_data.json` does not contain true post-1.05 shield-break HP multipliers, so `pulse_breaker` / `pve_shield` still use `PAInterference` as an approximate proxy.
- **Heuristic Calibration (`D-05`)**: `pve_hit_factor` and melee cycle durations remain uncalibrated heuristics pending in-game AC Test benchmarks.
- **Heuristic Optimization**: The optimizer uses beam search + coordinate ascent for fast interactive results (~290–560 ms on full 231-part catalogs, ~770 ms for upgrade scans) rather than exhaustive global search.
- **Mission Flag Coverage**: Some progression flags in `.sl2` are still mapped heuristically, falling back to owned-part inference when uncertain.

---

## Contributing

Contributions, bug reports, save-format findings, and mission-tactic tuning are very welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

---

## Data Sources & Credits

- **Patch 1.09 stats (231 parts)** and stat formulas referenced from **[matteosal/ac6-advanced-garage](https://github.com/matteosal/ac6-advanced-garage)** *(note: that upstream repo currently does not include a `LICENSE` file; data is kept strictly for community reference/tooling and is excluded from this repository's MIT License)*.
- **Internal part ID mappings** referenced from **[vawser/ACVI-Documentation](https://github.com/vawser/ACVI-Documentation)** (Paramdex) and **[DeltaSilver/Armored-Core-6-Archipelago](https://github.com/DeltaSilver/Armored-Core-6-Archipelago)**.
- **`BND4` container / AES-128-CBC key** referenced from **[Nordgaren/ArmoredCore6SaveTransferTool](https://github.com/Nordgaren/ArmoredCore6SaveTransferTool)**.

## License

Source code in this repository is licensed under the [MIT License](LICENSE). Third-party game data files referenced above remain subject to their respective sources/owners and FromSoftware's IP.

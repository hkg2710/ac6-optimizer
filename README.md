# AC6 Build Optimizer

A local web app for **Armored Core VI: Fires of Rubicon** (PC Steam). It reads your `AC60000.sl2` save file in **read-only mode**, detects every part you own, recalculates AC stats using **patch 1.09** formulas, and recommends **Top 5 distinct PvE builds** (optionally tailored to your current mission) with a direct comparison against your equipped AC.

> **EAC / Online Safety:** The app only decrypts `USER_DATA000` in memory to read owned parts, equipped build, and mission progression flags. **It never writes to or modifies your save file.**

---

## Features

- **Read-Only `AC60000.sl2` Save Parser**
  - Scans the default Steam folder `%APPDATA%\ArmoredCore6\<SteamID>\AC60000.sl2`.
  - Supports manual `.sl2` upload via browser and optional auto-watch to re-optimize when the game saves.
  - Decrypts `BND4` / AES-128-CBC and verifies the MD5 checksum; tracks Right/Left hand ownership separately (`R-Arm`, `L-Arm`, `R-Back`, `L-Back`).
  - Locked down for local use: binds to `127.0.0.1:8765`, no permissive CORS, and only allows reading auto-discovered paths inside the default AC6 Steam directory.
- **Demo / Sandbox Mode**: Try the tool without a save file using 3 inventory presets: `Early Game (Chapter 1)`, `Mid Game (Chapter 3-4)`, and `Full 231 Parts`.
- **Mission-Aware Build Advisor**: Covers 56 campaign missions (NG, NG+, and NG++) with terrain, enemy, boss, ammo, and tactical profiles — auto-detected from your save progress (or inventory-inferred) and selectable manually.
- **Current Build Diagnosis**: Identifies your current archetype, synergy strengths, and common build pitfalls (75k–80k deadweight zone, Firing Stance locks on Biped/RJ legs, low Firearm Spec arms on mid/long-range guns, Coral generator Supply Adj mismatch, melee on Tank legs, etc.).
- **5 PvE Presets**:
  - **Auto PvE Analysis** (`pve_auto`, default): scans your inventory and locks across strong PvE archetypes (`melee_rush`, `mid_kinetic`, `energy_spec`, `tetra_artillery`, `missile_kite`, `tank_juggernaut`, `pulse_breaker`).
  - **Boss / S-Rank** (`pve_boss`): prioritizes fast Stagger buildup, Direct Hit / Melee punish, and mobility (`ASSAULT ARMOR`).
  - **Mission / All-Rounder** (`pve_mission`): balances AP, sustained DPS, ammo/AoE clear, and smooth EN regen (`PULSE ARMOR`).
  - **Tank / Brute-Force** (`pve_tank`): maximizes AP, Stability, and Tank load limits (`TERMINAL ARMOR`).
  - **Shield Breaker (Pulse)** (`pve_shield`): prioritizes high `PA Interference` weapons for Balteus and shielded bosses (`ASSAULT ARMOR`).
- **Custom Weights & Hard Constraints**:
  - Sliders for `AP`, `Speed`, `Stagger`, `Damage`, `EN`, and `Stability`.
  - Lock any of the 12 slots, filter allowed leg types (`Bipedal`, `Reverse-Joint`, `Tetrapod`, `Tank`), and exclude specific parts.
  - Enforces legal builds: no `Overburdened`, `Arms Overburdened`, or `EN Shortfall`.
  - Handles `Tank` legs (no separate booster) and **Weapon Bay** rules (prevents duplicating the same weapon on arm and shoulder of the same side).
- **OS Tuning**: Manual sliders for damage bonuses (`Kinetic`, `Explosive`, `Energy`, `Melee`, `Direct Hit`), `ACS Mitigation`, `Weapon Bay`, and unlocked `Core Expansion` toggles (saved in `localStorage`).
- **Worthwhile Upgrades Tab**: Tests single-slot swaps with unowned parts against your current best build, plus a **Dream Build (Full 231 parts)** with missing parts listed.

---

## Installation & Running

### Requirements
- Windows for automatic Steam save detection (manual `.sl2` upload and Demo mode work cross-platform).
- Python **3.10+** (tested on Python 3.12+ / 3.14).

### Install Dependencies
```bash
git clone https://github.com/hkg2710/ac6-optimizer.git
cd ac6-optimizer
python -m pip install -r requirements.txt
```

### Start the App
- **Quick start (Windows):** double-click [`start.bat`](start.bat).
- **Manual:**
  ```bash
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
  ```
  Then open `http://127.0.0.1:8765` in your browser.

---

## Project Structure

```text
ac6-optimizer/
├── backend/
│   ├── main.py          # FastAPI server, API routes, Demo/Sandbox presets
│   ├── missions.py      # Mission tactical catalog loader and validation
│   ├── optimizer.py     # Beam search (weapons) + coordinate ascent (frame/inner) & upgrades
│   ├── save_parser.py   # Read-only AC60000.sl2 parser (BND4 + AES-128-CBC + MD5)
│   └── stats.py         # 231-part catalog & patch 1.09 AC stat/diagnosis formulas
├── data/
│   ├── id_map.json      # Internal part ID -> part name mapping (227/227 non-expansion parts)
│   ├── missions.json    # 56-mission tactical profiles (NG / NG+ / NG++)
│   └── parts_data.json  # Patch 1.09 stats for 231 parts
├── static/
│   ├── app.js           # Client state, API calls, save auto-watch, build comparison UI
│   ├── index.html       # Web UI layout
│   └── style.css        # Dark-slate theme
├── tests/
│   └── test_core.py     # Unit & integration tests (formulas, optimizer, missions, SL2 parser, API)
├── CONTRIBUTING.md
├── LICENSE
├── requirements.txt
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
python -m unittest tests/test_core.py -v
```

The test suite covers patch 1.09 formulas, Tank/booster rules, `EN Shortfall`/`Overburdened`, `EnergyFirearmSpec` exclusions, `OS Tuning` edge cases, synthetic encrypted `.sl2` / truncated `BND4` parsing, mission progression inference, mission catalog schema validation, `Weapon Bay` rules, lock/exclude handling, upgrade analysis, and API validation.

---

## Known Limitations

- **OS Tuning & Core Expansions**: The exact byte layout inside the `OsReinforce` section (80 bytes) is not fully documented publicly yet. Because of this, `Core Expansion` unlocks and OS damage sliders are not auto-parsed from `.sl2`; the UI prompts you to set them manually when OS data is present.
- **COAM Prices & Shop Unlocks**: The Upgrades tab evaluates the full patch 1.09 parts database and does not yet include COAM prices or chapter shop unlock conditions.
- **Heuristic Optimization**: The optimizer uses beam search + coordinate ascent for fast interactive results (~100–300 ms) rather than exhaustive global search.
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

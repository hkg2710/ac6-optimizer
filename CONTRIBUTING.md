# Contributing to AC6 Build Optimizer

Thanks for your interest in helping improve **AC6 Build Optimizer**! Bug reports, balance/mission notes, save-format discoveries, and pull requests are all welcome.

## Ground Rules

- **Read-only only:** Never add code that writes to, patches, or modifies `.sl2` save files or game memory.
- **No external save uploads:** Save parsing stays 100% local in memory (`127.0.0.1`).
- **Keep dependencies minimal:** Prefer Python's standard library and the existing packages in `requirements.txt`.
- **Keep everything in English:** Use exact in-game Armored Core VI part and stat names (`AP`, `EN Load`, `Attitude Stability`, `PA Interference`, etc.).
- **Add or update a test** when changing stat formulas, optimizer behavior, save parsing, or `data/missions.json`.

## Local Setup

```bash
git clone https://github.com/<your-username>/ac6-optimizer.git
cd ac6-optimizer
python -m pip install -r requirements.txt
```

Run the web app locally:

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

## Running Tests

```bash
python -m unittest tests/test_core.py -v
```

GitHub Actions automatically runs this suite on pushes and pull requests.

## Good Areas to Contribute

If you're looking for a concrete place to jump in:

1. **OS Tuning (`OsReinforce`) save decoding:** Documenting and verifying the 80-byte `OsReinforce` layout in `AC60000.sl2` so OS damage bonuses and `Core Expansion` unlocks can be auto-detected accurately.
2. **COAM prices & shop unlock progression:** Adding part costs and chapter unlock availability so the **Worthwhile Upgrades** tab only recommends parts you can actually buy right now.
3. **Mission progression flags & tactics tuning:** Expanding verified `.sl2` progression flags and refining `data/missions.json` weights/archetypes (especially NG+ / NG++ missions).
4. **Stat formula verification:** Double-checking edge-case weapons and patch 1.09 mechanics against in-game Garage numbers.
5. **UI/UX & accessibility polish:** Improving readability, keyboard navigation, or mobile/narrow-window layout in `static/`.

## Pull Request Workflow

1. Fork the repository and create a branch from `main`.
2. Make a focused change (avoid mixing unrelated refactors with bug fixes).
3. Run `python -m unittest tests/test_core.py -v` and confirm all tests pass.
4. Open a PR describing **what changed**, **why**, and how you verified it (screenshots are great for UI changes).
5. **Do not commit real `.sl2` save files** or personal Steam IDs.

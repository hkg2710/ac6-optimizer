# Nexus Mods Release Kit (Source Package) — Short Design

## Intent & Why
Publish **AC6 Build Optimizer** on Nexus Mods as a discovery/promotion listing that still provides a genuinely usable, lightweight, offline-safe local download (complying with Nexus Mods rules) while linking prominently to the live GitHub Pages web app (`https://hkg2710.github.io/ac6-optimizer/`) and GitHub repository (`https://github.com/hkg2710/ac6-optimizer`).

## Goals
- Deterministic packaging script (`scripts/build_nexus_package.py`) outputting `release/ac6-build-optimizer-v1.0.0.zip` containing only runtime files (~250–350 KB, zero dev/test/untracked junk).
- Unit test in `tests/test_core.py` verifying the `.zip` contains all required runtime files and excludes `tests/`, `docs/`, `pages/`, `scripts/`, `dist/`, `.github/`, `param/`, `xml/`, `__pycache__/`, `.sl2`, and `data/regulation.bin`.
- Complete Nexus Mods listing kit under `nexus/`:
  - `nexus/description.bbcode` — ready-to-paste BBCode page description (hero summary, Live Web App + GitHub links, features, EAC-safe/privacy note, local install steps, FAQ, changelog, credits & permissions note).
  - `nexus/upload-guide.md` — concise form-fill cheat sheet (Mod Name, Category, Version, Short Summary, Tags, Requirements, Permissions checkbox guidance including the `matteosal/ac6-advanced-garage` no-license caveat).
  - `nexus/screenshots/` — 4 clean 1440×900 PNG screenshots captured via Playwright against the real local app (Results/Top 5, Worthwhile Upgrades, Arena Brief, Owned Parts).
- Add `release/` to `.gitignore` (generated zip stays out of git; screenshots/copy live in `nexus/` — or builder call whether to ignore generated zip only).

## Non-Goals
- No Windows `.exe` / PyInstaller build (avoids 30+ MB bloat and unsigned VirusTotal false positives).
- No automated upload to Nexus Mods (user uploads using their own Nexus account).
- No modification to `data/parts_data.json` or re-extraction from `data/regulation.bin`.
- No auto-updater or automatic `pip install` inside `start.bat` (keeps local tool 100% offline-clean for Nexus rules).

## Anti-Goals
- Bundling `data/regulation.bin`, `.sl2` saves, untracked `docs/`, `tests/`, or `.superpowers/`.
- Presenting a redirect-only page with no working download.
- Claiming redistribution rights over `matteosal/ac6-advanced-garage` data without noting the upstream no-license caveat.

## Constraints
- Reuse existing `start.bat`, `requirements.txt`, `LICENSE`, `README.md`, `backend/*.py`, `data/*.json`, `static/*` as single source of truth.
- Explicit file allowlist in `scripts/build_nexus_package.py` (matching `scripts/build_pages.py` pattern).
- Screenshots must be real rendered UI from the app (using Demo `midgame` / `full` presets so no personal save path or Steam ID leaks into screenshots!).

## Approaches Considered
1. **Lightweight Python Source `.zip` + Listing Kit (Chosen):** ~250 KB, zero VirusTotal false positives, simple maintainable script, nudges zero-install users to the live GitHub Pages web app while giving local PC users full `%APPDATA%` auto-scan.
2. **PyInstaller Portable `.exe` `.zip` + Listing Kit:** rejected — 25–40 MB, extra build dependency/complexity, and high risk of unsigned VirusTotal flags on Nexus Mods.

## Decided Design
- `scripts/build_nexus_package.py`: builds `release/ac6-build-optimizer-v<version>.zip` with a single top-level folder `ac6-build-optimizer/` containing allowlisted `backend/*.py` (all 10 modules including `main.py`), 4 `data/*.json`, 3 `static/*`, `start.bat`, `requirements.txt`, `README.md`, and `LICENSE`.
- `scripts/capture_nexus_screenshots.py`: starts local FastAPI temporarily on a free port, loads Demo `midgame` (no Steam ID / real save leak), captures 4 clean 1440×900 PNGs into `nexus/screenshots/`.
- `nexus/description.bbcode` & `nexus/upload-guide.md`: complete English listing copy (matching Nexus Mods audience) with live links, permissions transparency, and step-by-step upload checklist.
- Add `release/` to `.gitignore`.

## Left to the Builder
- Exact version string default (`1.0.0`, overridable via CLI arg if handy — keep minimal).
- Exact BBCode layout/section emojis and wording in `nexus/description.bbcode`.
- Exact 4 Demo views/tabs captured in `nexus/screenshots/`.
- Whether `nexus/screenshots/*.png` are committed or kept local (leaving them in `nexus/screenshots/` ready to upload).

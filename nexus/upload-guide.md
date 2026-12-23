# Nexus Mods Upload Guide — AC6 Build Optimizer

> **Before clicking Publish — Permissions Check:**
> `data/parts_data.json` is referenced from `matteosal/ac6-advanced-garage`, which currently has **no LICENSE file** upstream. Under Nexus Mods policy, "no license" defaults to "permission required" (credit alone may not suffice if someone reports it). Before publishing, either:
> 1. Reach out to `matteosal` to confirm permission, **or**
> 2. Re-extract the part stats directly from your own game's `regulation.bin`.

## 1. Basic Mod Details
- **Game:** Armored Core VI: Fires of Rubicon
- **Mod Name:** `AC6 Build Optimizer (Patch 1.09)`
- **Category:** `Utilities`
- **Version:** `1.0.0`
- **Short Description / Summary** (≤ 250 chars):
  `Read-only AC6 PvE build optimizer (patch 1.09). Parses AC60000.sl2, compares Top 5 Campaign/Arena builds & upgrades. Runs in-browser (GitHub Pages) or locally via Python.`
- **Language:** English
- **Adult Content:** No

## 2. Detailed Description
Paste the entire contents of [`nexus/description.bbcode`](description.bbcode) into the Nexus Mods Description editor (BBCode mode).

## 3. Links
- **Live Web App:** `https://hkg2710.github.io/ac6-optimizer/`
- **GitHub Repository:** `https://github.com/hkg2710/ac6-optimizer`
- **Issues / Bug Reports:** `https://github.com/hkg2710/ac6-optimizer/issues`

## 4. Files to Upload
- **Main File:** `release/ac6-build-optimizer-v1.0.0.zip` (built via `python scripts/build_nexus_package.py`)
- **File Name on Nexus:** `AC6 Build Optimizer v1.0.0`
- **File Version:** `1.0.0`
- **File Description:** `Lightweight Python source package (~150 KB, offline local server at 127.0.0.1:8765). Requires Python 3.10+. Prefer zero install? Use the live GitHub Pages web app linked in the description.`
- **Remove old versions / Mod Manager download:** Optional (standalone utility, not a game-folder mod — users extract anywhere and run manually).

## 5. Requirements
- **Off-site requirements:** `Python 3.10+` (`https://www.python.org/downloads/`) — only needed if running the local download; not needed for the GitHub Pages web app.

## 6. Suggested Tags
`Utilities`, `Tools`, `Quality of Life`, `Fair and Balanced`, `Lore-Friendly` *(pick matching tags available on the AC6 Nexus page)*.

## 7. Images (Captured via `scripts/capture_nexus_screenshots.py`)
All 4 screenshots use the built-in `Mid Game` Demo preset with `APPDATA` cleared (zero Steam ID or personal save paths exposed):
1. `nexus/screenshots/01-top5-results.png` — *Top 5 PvE builds with stat comparison vs. equipped AC* (**Main/Hero image**)
2. `nexus/screenshots/02-worthwhile-upgrades.png` — *Worthwhile Upgrades tab with COAM prices, chapter filter, and Dream Build*
3. `nexus/screenshots/03-arena-brief.png` — *Arena opponent advisor with tactical brief and tailored Top 5 builds*
4. `nexus/screenshots/04-owned-parts.png` — *Owned Parts inventory browser detected from save/demo*

## 8. Permissions & Credits Settings
- Tick credits accurately referencing `matteosal/ac6-advanced-garage`, `vawser/ACVI-Documentation`, `DeltaSilver/Armored-Core-6-Archipelago`, and `Nordgaren/ArmoredCore6SaveTransferTool`.
- Keep third-party data exclusion clear (MIT License applies to this repo's source code only).
- Do **not** claim exclusive rights over FromSoftware / Bandai Namco game data or upstream reference data.

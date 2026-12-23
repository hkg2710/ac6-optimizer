# Nexus Mods Release Kit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a verified, clean lightweight Python source `.zip` (`release/ac6-build-optimizer-v1.0.0.zip`), 4 real UI screenshots (`nexus/screenshots/`), and ready-to-paste Nexus Mods listing copy (`nexus/description.bbcode`, `nexus/upload-guide.md`) linking to GitHub Pages and the GitHub repo.

**Architecture:** Mirror `scripts/build_pages.py`'s explicit-allowlist pattern in `scripts/build_nexus_package.py` (stdlib `zipfile`), reuse Playwright (dev dep) in `scripts/capture_nexus_screenshots.py` against a temporary local FastAPI server on Demo `midgame`, and store static BBCode + upload checklist in `nexus/`.

**Tech Stack:** Python 3.12 stdlib (`zipfile`, `pathlib`), Playwright Chromium (existing dev dep), Markdown/BBCode.

**Spec:** [2026-12-23-nexus-mods-release-kit-design.md](../specs/2026-12-23-nexus-mods-release-kit-design.md)

## Global Constraints
- Explicit allowlist only: include `backend/*.py` (all 10 modules), 4 `data/*.json`, 3 `static/*`, `start.bat`, `requirements.txt`, `README.md`, `LICENSE`; exclude `tests/`, `docs/`, `pages/`, `scripts/`, `dist/`, `.github/`, `param/`, `xml/`, `__pycache__/`, `.sl2`, and `data/regulation.bin`.
- Zero personal data leak: screenshots use Demo `midgame` preset (never auto-load a local Steam save or reveal a Steam ID path).
- Do not modify `data/parts_data.json` or `start.bat`.
- Add `release/` to `.gitignore`.
- Transparently note `matteosal/ac6-advanced-garage` no-license caveat in `nexus/description.bbcode` and `nexus/upload-guide.md`.

## Review Focus
1. **Zip layout & path normalization:** archive uses forward slashes and wraps everything in a single top-level `ac6-build-optimizer/` folder (no stray absolute Windows paths or `__pycache__`).
2. **No sensitive/excluded files leak into archive:** assert `.sl2`, `regulation.bin`, `tests/`, `docs/`, `pages/`, `scripts/`, `dist/`, and `.github/` are absent.
3. **Screenshot privacy:** `scripts/capture_nexus_screenshots.py` explicitly selects Demo `midgame` and asserts `#saveStatus` contains `Demo` (never a real save path).
4. **Offline Nexus compliance & accurate URLs:** `description.bbcode` links only to verified URLs (`https://hkg2710.github.io/ac6-optimizer/`, `https://github.com/hkg2710/ac6-optimizer`) and states `Python 3.10+` + manual `pip install -r requirements.txt` cleanly.
5. **Version & integrity:** default version `1.0.0` builds deterministically with `zipfile.ZIP_DEFLATED` and passes `zipfile.ZipFile.testzip() is None`.

---

### Task 1: `scripts/build_nexus_package.py`, `.gitignore` (`release/`), and unit test

**Files:**
- Create: `scripts/build_nexus_package.py`
- Modify: `.gitignore`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces in `scripts/build_nexus_package.py`:
  - `RUNTIME_BACKEND_FILES`: all 10 `.py` files (`__init__.py`, `arena.py`, `core_api.py`, `main.py`, `missions.py`, `optimizer.py`, `save_parser.py`, `scoring.py`, `stats.py`, `upgrades.py`)
  - `RUNTIME_DATA_FILES`: `("arena.json", "id_map.json", "missions.json", "parts_data.json")`
  - `RUNTIME_STATIC_FILES`: `("app.js", "index.html", "style.css")`
  - `RUNTIME_ROOT_FILES`: `("LICENSE", "README.md", "requirements.txt", "start.bat")`
  - `build_nexus_package(version: str = "1.0.0", out_dir: Path | None = None) -> Path`

- [ ] **Step 1: Add failing test `test_build_nexus_package_layout` in `tests/test_core.py`**
  - Calls `build_nexus_package(version="1.0.0", out_dir=tmp_path)`.
  - Asserts zip exists, `zf.testzip() is None`, every entry starts with `ac6-build-optimizer/`, zero backslashes, all allowlisted files present, and none of `regulation.bin`, `.sl2`, `__pycache__`, `tests/`, `docs/`, `pages/`, `scripts/`, `dist/`, `.github/` exist.
- [ ] **Step 2: Run test to verify RED**
  - Run: `python -m unittest tests.test_core.TestStaticPagesSupport.test_build_nexus_package_layout -v`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'scripts.build_nexus_package'`).
- [ ] **Step 3: Implement `scripts/build_nexus_package.py` and add `release/` to `.gitignore`**
- [ ] **Step 4: Run test & build the release `.zip`**
  - Run: `python -m unittest tests.test_core.TestStaticPagesSupport.test_build_nexus_package_layout -v; python scripts/build_nexus_package.py`
  - Expected: PASS and `release/ac6-build-optimizer-v1.0.0.zip` created cleanly (~200–350 KB).
- [ ] **Step 5: Commit** (`scripts/build_nexus_package.py`, `.gitignore`, `tests/test_core.py`).

---

### Task 2: Real UI screenshot capture script (`scripts/capture_nexus_screenshots.py`)

**Files:**
- Create: `scripts/capture_nexus_screenshots.py`
- Output: `nexus/screenshots/01-top5-results.png`, `02-worthwhile-upgrades.png`, `03-arena-brief.png`, `04-owned-parts.png`

**Interfaces:**
- Starts local FastAPI on a free port with `APPDATA` cleared in the child env (guaranteeing no real Steam save is ever auto-loaded!), selects Demo `midgame`, asserts `#saveStatus` contains `Demo`, captures 4 clean 1440×900 PNGs.

- [ ] **Step 1: Write `scripts/capture_nexus_screenshots.py`**
- [ ] **Step 2: Run `python scripts/capture_nexus_screenshots.py` and inspect all 4 PNGs via `read_file`**
  - Expected: 4 crisp PNGs showing real UI, zero Steam ID / local path leaks, zero console/HTTP errors.
- [ ] **Step 3: Commit script (and screenshots if clean)** — keep check crisp.

---

### Task 3: Nexus Mods Listing Kit (`nexus/description.bbcode` & `nexus/upload-guide.md`)

**Files:**
- Create: `nexus/description.bbcode`
- Create: `nexus/upload-guide.md`

- [ ] **Step 1: Author `nexus/description.bbcode`** (English, valid Nexus Mods BBCode: hero intro, live GitHub Pages + GitHub repo links, features, EAC-safe/privacy, browser vs local install, FAQ, v1.0.0 changelog, credits + transparent `matteosal` no-license note).
- [ ] **Step 2: Author `nexus/upload-guide.md`** (form-fill cheat sheet: Title, Category, Short Summary ≤ 250 chars, Version `1.0.0`, Main File upload path, Requirements, Tags, Images order/captions, Permissions checklist & `matteosal` action item).
- [ ] **Step 3: Quick sanity check** (verify balanced BBCode tags `[b]/[i]/[u]/[url]/[list]/[code]/[size]/[color]` and zero broken/unverified URLs).
- [ ] **Step 4: Commit** (`nexus/description.bbcode`, `nexus/upload-guide.md`).

---

### Task 4: Final verification & report

- [ ] **Step 1:** Run `python -m compileall -q scripts tests` and `python -m unittest tests.test_core.TestStaticPagesSupport -v`.
- [ ] **Step 2:** Verify `release/ac6-build-optimizer-v1.0.0.zip` size, contents count, and `git status` clean of unintended files.
- [ ] **Step 3:** Give user exact file paths + ready-to-follow upload checklist.

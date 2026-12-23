# GitHub Pages Deployment (Pyodide Client-Side) — Design

## Intent & Why
Deploy **AC6 Build Optimizer** to GitHub Pages (`https://hkg2710.github.io/ac6-optimizer/`) so anyone can use the complete app directly in their browser with:
- Zero Python installation and zero backend hosting cost.
- Exact patch 1.09 stat, scoring, optimizer, upgrade, mission, arena, and save-parsing parity with the local app.
- 100% client-side privacy: uploaded `AC60000.sl2` save files are decrypted and parsed inside the user's browser and never leave their machine.

## Goals
- Full feature parity with the local FastAPI app in a static GitHub Pages deployment:
  - `/api/meta`, all 3 Demo/Sandbox presets (`chapter1`, `midgame`, `full`).
  - Campaign & Arena modes, all PvE presets, custom weights, target archetype filter, Weapon Bay swap styles, lock/exclude parts, leg-type filter, OS Tuning auto-decode + manual override + `localStorage` persistence.
  - Worthwhile Upgrades (owned quick fixes, single-slot & combo shop upgrades, chapter filter, score/value sort, Dream Build).
  - Owned Parts inventory tab, build comparison table, and Markdown export (`Copy Build`).
  - Read-only `.sl2` upload with full `BND4` + `AES-128-CBC` + `MD5` verification.
- Browser-native **Auto-refresh** equivalent on Chromium (Chrome/Edge) via the File System Access API (`showOpenFilePicker`), polling `getFile()` for `lastModified` / `size` changes when the user grants access to their `AC60000.sl2` file. Graceful fallback on Firefox/Safari.
- Keep local FastAPI mode (`start.bat` / `uvicorn backend.main:app`) unchanged, including `%APPDATA%\ArmoredCore6` auto-scan and auto-watch.
- Single source of truth: reuse `backend/*.py` and the 4 tracked `data/*.json` files directly.
- Automated deployment via GitHub Actions on push to `main` (and `workflow_dispatch`).

## Non-Goals
- No external backend server (Render, Fly.io, Hugging Face Spaces, etc.).
- No silent scanning of `%APPDATA%\ArmoredCore6\...` from the browser (impossible under browser sandbox security).
- No bundling of `data/regulation.bin` (untracked, unused at runtime), `docs/`, `scripts/`, or `tests/`.
- No service worker / offline PWA installation support in this change.

## Anti-Goals
- Uploading user `.sl2` files to any third-party server.
- Porting or duplicating patch 1.09 formulas/heuristics in JavaScript (causes silent drift vs. `backend/` and `tests/test_core.py`).
- Breaking local FastAPI execution or existing tests (`tests/test_app.js`, `tests/test_core.py`, `tests/test_e2e_smoke.py`).

## Constraints
- GitHub Pages hosts static files only under the repository subpath `/<repo>/` (here `/ac6-optimizer/`).
- `static/index.html` currently uses root-relative `/static/style.css?v=4` and `/static/app.js?v=4`; Pages builds must serve them via relative `./` paths.
- Six backend modules (`arena.py`, `missions.py`, `optimizer.py`, `scoring.py`, `stats.py`, `upgrades.py`) use **100% Python stdlib**.
- `backend/save_parser.py` imports `cryptography` at module top level solely for raw unpadded AES-128-CBC decryption inside `_decrypt_entry(raw)` (line 177). Installing a `cryptography` wheel in Pyodide adds multi-MB bloat and startup latency.
- `backend/main.py` imports `fastapi`, `pydantic`, and `starlette`, and currently defines `DEMO_PRESETS` and the `get_meta()` / `api_get_demo()` response shapes. Pyodide must not load `fastapi` or `pydantic`.
- `static/app.js` funnels all API traffic through `fetchJson(url, opts)` (calling `fetch(url, opts)`).
- Web Crypto API (`crypto.subtle`) supports `AES-CBC` with PKCS#7 padding, not raw unpadded AES-128-CBC. To decrypt raw `ct` with `rawIv` using zero dependencies:
  1. Take `lastBlock = ct.slice(-16)`.
  2. Call `padBlock = await crypto.subtle.encrypt({ name: "AES-CBC", iv: lastBlock }, key, new Uint8Array(0))`. (PKCS#7 pads 0 bytes to 16 bytes of `0x10`, producing `E_K(0x10^16 ⊕ lastBlock)`.)
  3. Decrypt `concat(ct, padBlock)` with `{ name: "AES-CBC", iv: rawIv }`; the trailing block decrypts to `0x10^16` and Web Crypto strips it cleanly, returning the exact raw plaintext of `ct` at native hardware speed.
- `window.showOpenFilePicker` is Chromium-only (Chrome/Edge); Firefox and Safari do not implement it.

## Approaches
1. **GitHub Pages + Pyodide in a Web Worker (Chosen):**
   - Runs the real `backend/*.py` modules inside a Pyodide WASM worker, with Web Crypto handling raw AES-128-CBC decryption and a thin JS `fetch` interceptor translating `/api/*` calls.
   - Trade-off: first visit downloads Pyodide (~8–15 MB WASM, browser-cached afterwards, a few seconds startup). Gains exact Python parity, zero server cost, zero save-file uploads, and a small, maintainable diff.
2. **GitHub Pages UI + External FastAPI Host (Render / Fly.io / HF Spaces):**
   - Rejected: no longer pure GitHub Pages, free tiers suffer 30–60 s cold starts, and users must upload `.sl2` saves to a third-party server.
3. **Full Python → JavaScript Port:**
   - Rejected: requires rewriting ~280 KB of intricate patch 1.09 formulas, heuristics, and save parsing, creating permanent drift and double maintenance burden.

## Architecture (Decided)

### 1. Shared stdlib API module (`backend/core_api.py`)
- Extract `DEMO_PRESETS`, `make_meta_payload(has_local_save=..., is_static_pages=...)`, `make_demo_payload(demo_id)`, and target-exclusivity validation from `backend/main.py` into `backend/core_api.py` (pure Python stdlib, no FastAPI/Pydantic).
- `backend/main.py` imports from `backend/core_api.py` with identical HTTP routes, status codes, and Pydantic models.
- `make_meta_payload(...)` includes `is_static_pages: bool` (`False` in FastAPI mode, `True` in Pages mode).

### 2. Lazy crypto support in `backend/save_parser.py`
- Make `cryptography` optional at import time (still required by default when `decrypt_fn` is not provided, preserving local error behavior and strictness).
- Add an optional `decrypt_fn` parameter (or `decrypted_user_data0` bypass — builder's choice; keep diff minimal) to `parse_save_bytes(buf, source_label="uploaded.sl2", ...)`:
  - Local Python calls `parse_save_bytes(buf, ...)` using `cryptography` as before.
  - Pyodide worker uses Web Crypto to decrypt `USER_DATA000` (via the empty-plaintext padding-block trick above) and passes the decrypted bytes or callable into `save_parser.py` for BND4/section/MD5/inventory/mission/arena/OS parsing.

### 3. Pages runtime (`pages/pyodide-bridge.js` & `pages/py-worker.js`)
- `pages/py-worker.js`:
  - Loads a pinned Pyodide version from CDN (e.g., jsDelivr) and fetches `./py/backend/*.py` + `./py/data/*.json` into Pyodide's virtual FS so `Path(__file__).resolve().parent.parent / "data"` resolves naturally without altering backend path logic.
  - Dispatches `meta`, `demo`, `optimize`, `upgrades`, and `upload_save` off the main thread so ~0.5–2 s optimization/upgrade scans never freeze the UI.
  - Validates request fields matching `OptimizeRequest` / `UpgradesRequest` (e.g., `mission_id` vs `arena_id` exclusivity, `swap_style` literals, `max_chapter` 1–5, `sort_by`, 100 MB save limit) and returns structured `{ status, data }` / `{ status, detail }` errors matching FastAPI.
- `pages/pyodide-bridge.js`:
  - Spawns `./py-worker.js` and intercepts `window.fetch` **only** for same-origin `/api/*` requests (leaving all other fetches untouched).
  - Routes:
    - `GET /api/meta` → worker `meta` (`has_local_save: false`, `is_static_pages: true`)
    - `GET /api/demo/{id}` → worker `demo`
    - `POST /api/optimize` → worker `optimize`
    - `POST /api/upgrades` → worker `upgrades`
    - `POST /api/saves/upload` → extracts `file` from `FormData`, checks `<= 100 MB`, reads `ArrayBuffer`, parses via worker (with Web Crypto AES-128-CBC decryption)
    - `GET /api/saves/load` → `404` JSON error (never hangs)
    - `GET /api/saves/check` → `{ exists: false, mtime: null, size: null }`
  - Updates `#saveStatus` during Pyodide initialization (e.g., `"Loading Python engine..."`) and reports clear error messages if WASM or bundle loading fails.
  - Wait: `init()` in `static/app.js` runs immediately on load and calls `fetchJson("/api/meta")`; `pyodide-bridge.js` must load **before** `app.js` and queue `/api/meta` until the worker signals ready.

### 4. File System Access API Auto-Refresh (`static/app.js`)
- Only enabled when `state.meta.is_static_pages === true`. Local FastAPI behavior stays identical.
- On Chromium (`typeof window.showOpenFilePicker === "function"`):
  - `Scan Save` (`#btnAutoLoad`) opens the `.sl2` file picker, stores the `FileSystemFileHandle` in memory, reads & parses the file via the existing upload path, and records `lastModified`/`size`.
  - `startSaveWatcher()` polls `handle.getFile()` every 6 s (when `!document.hidden` and `#watchSave` is checked) and re-parses + re-optimizes automatically when `lastModified` or `size` changes.
- On browsers without `showOpenFilePicker` (Firefox/Safari):
  - `Scan Save` triggers the standard `Upload .sl2` file input (or is disabled/hidden while `Upload .sl2` stays primary), and `#watchSave` is disabled with an explanatory tooltip.
- Because `state.meta.has_local_save` is `false` on Pages, initial load smoothly enters Demo Chapter 1 once Pyodide is ready, matching existing fresh-PC behavior.

### 5. Static bundle builder (`scripts/build_pages.py`) & Workflow (`.github/workflows/pages.yml`)
- `scripts/build_pages.py` builds `dist/`:
  - Copies `static/index.html`, `static/style.css`, `static/app.js` → `dist/`.
  - Rewrites `/static/` references in `dist/index.html` to `./`, and injects `<script src="./pyodide-bridge.js"></script>` before `./app.js`.
  - Copies `pages/pyodide-bridge.js` and `pages/py-worker.js` → `dist/`.
  - Copies runtime `backend/*.py` (excluding `main.py`) → `dist/py/backend/` and the 4 runtime `data/*.json` files → `dist/py/data/`.
  - Emits an empty `dist/.nojekyll` file.
- `.github/workflows/pages.yml`:
  - Triggers on `push` to `main` and `workflow_dispatch`.
  - Runs `python scripts/build_pages.py`, uploads `dist/` with `actions/upload-pages-artifact@v3`, and deploys with `actions/deploy-pages@v4`.
  - Permissions: `contents: read`, `pages: write`, `id-token: write`. Concurrency group `pages` (`cancel-in-progress: false`).
  - **One-time repo prerequisite:** set **Settings → Pages → Source** to **GitHub Actions** on GitHub.
- Add `dist/` to `.gitignore`.

## Verification Requirements
- Existing test suites remain green: `node --test tests/test_app.js`, `python -m unittest tests/test_core.py -v`, and `python tests/test_e2e_smoke.py`.
- Unit check validating `scripts/build_pages.py` output (`dist/` contains relative asset paths, runtime `.py`/`.json` files, `.nojekyll`, and excludes `main.py` and `regulation.bin`).
- End-to-end verification against `dist/` served under `/ac6-optimizer/` (e.g., Playwright or headless browser check):
  - Pyodide initializes and loads Demo Chapter 1.
  - Optimize + Worthwhile Upgrades + Arena + Campaign work and match local API output structure.
  - Synthetic encrypted `.sl2` upload decrypts via the Web Crypto padding-block trick and passes MD5 check (`md5_ok: true`).

## Left to the Builder
- Exact pinned Pyodide CDN version (pick a current stable release on jsDelivr; never use unpinned `latest`).
- Whether `save_parser.py` receives a `decrypt_fn` callback or pre-decrypted `USER_DATA000` bytes (choose whichever yields the smallest clean diff).
- Whether `pages/py-worker.js` performs Web Crypto decryption itself or receives the decrypted `USER_DATA000` buffer from `pyodide-bridge.js` (note: keeping it inside the worker keeps the main thread non-blocking for large `.sl2` files).
- Exact UI wording/tooltip tweaks for `#btnAutoLoad` and `#watchSave` in Pages mode.
- Whether `FileSystemFileHandle` stays purely in memory (recommended for v1) rather than persisted in IndexedDB.
- Whether `.github/workflows/pages.yml` runs independently on `push` to `main` or waits on `test.yml`.
- Cache-busting query strings in `dist/index.html` (e.g., leaving `?v=4` or deriving from git SHA).

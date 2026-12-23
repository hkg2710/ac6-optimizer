# GitHub Pages Deployment (Pyodide) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy the full AC6 Build Optimizer (including read-only `.sl2` save parsing, optimizer, upgrades, Campaign/Arena, and Chromium file auto-refresh) to GitHub Pages using Pyodide in a Web Worker with zero server hosting and 100% client-side privacy.

**Architecture:** Extract the FastAPI-free metadata/demo/validation layer into `backend/core_api.py` and allow `backend/save_parser.py` to accept an optional `decrypt_fn` callback so Pyodide needs zero third-party wheels. A Web Worker (`pages/py-worker.js`) runs the real `backend/*.py` modules with Web Crypto raw AES-128-CBC decryption, bridged transparently via a `/api/*` `fetch` interceptor (`pages/pyodide-bridge.js`). A small build script (`scripts/build_pages.py`) emits `dist/` for `.github/workflows/pages.yml`.

**Tech Stack:** Python 3.12 (stdlib for runtime, FastAPI/cryptography for local mode), Pyodide (pinned CDN version in Web Worker), Web Crypto API (`crypto.subtle` AES-CBC), vanilla HTML/CSS/JS, GitHub Actions (`upload-pages-artifact@v3`, `deploy-pages@v4`).

**Spec:** [2026-12-23-github-pages-pyodide-design.md](../specs/2026-12-23-github-pages-pyodide-design.md)

## Global Constraints
- Zero Python installation and zero external backend servers; GitHub Pages serves static files under `/ac6-optimizer/`.
- Single source of truth: reuse `backend/*.py` (excluding `main.py`) and the 4 tracked `data/*.json` files (`arena.json`, `id_map.json`, `missions.json`, `parts_data.json`); never bundle `data/regulation.bin`, `docs/`, `scripts/`, or `tests/`.
- `.sl2` save files are decrypted and parsed strictly client-side in the browser and never leave the user's machine.
- Local FastAPI mode (`start.bat` / `uvicorn backend.main:app`) stays unchanged, including `%APPDATA%\ArmoredCore6` auto-scan and auto-watch.
- Existing suites (`node --test tests/test_app.js`, `python -m unittest tests/test_core.py -v`, `python tests/test_e2e_smoke.py`) remain green.
- Add `dist/` to `.gitignore`; one-time manual prerequisite: set GitHub repo **Settings → Pages → Source** to **GitHub Actions**.
- Pin Pyodide to an explicit stable CDN version (never unpinned `latest`).

## Review Focus
1. **Raw AES-128-CBC padding-block decryption edge cases:** the Web Crypto empty-plaintext padding-block trick must match `cryptography` byte-for-byte on 1-block and multi-block ciphertexts, and reject short (`< IV_SIZE + CHECKSUM_TAIL + 16`) or non-multiple-of-16 payloads with HTTP `400` without crashing the worker.
2. **Importing `backend/core_api.py` and `backend/save_parser.py` without `cryptography`:** must succeed cleanly in Pyodide (when `cryptography` is absent), while still failing loudly if `parse_save_bytes` is called with neither `cryptography` nor `decrypt_fn`.
3. **Subpath & fetch interception isolation:** `pyodide-bridge.js` must intercept only same-origin `/api/*` requests and pass CDN/Pyodide/`./py/*` fetches untouched; `dist/index.html` must contain zero root-relative `/static/` paths.
4. **Worker-side request validation parity:** `/api/optimize` and `/api/upgrades` reject simultaneous `mission_id` + `arena_id` (`400`), invalid `swap_style`/`sort_by`/`max_chapter` (`400`), unknown demo ID (`404`), and `.sl2` files `> 100 MB` (`400`).
5. **Startup queueing & Chromium vs. non-Chromium watch fallback:** `pyodide-bridge.js` queues `/api/meta` until the worker is ready; browsers lacking `showOpenFilePicker` disable `#watchSave` cleanly instead of throwing; `startSaveWatcher()` skips polling when `document.hidden` and never overlaps concurrent `getFile()` reads.

---

### Task 1: Shared stdlib `backend/core_api.py` & optional `decrypt_fn` in `backend/save_parser.py`

**Files:**
- Create: `backend/core_api.py`
- Modify: `backend/main.py`
- Modify: `backend/save_parser.py`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces in `backend/core_api.py` (100% Python stdlib, no FastAPI/Pydantic imports):
  - `DEMO_PRESETS: dict[str, dict[str, Any]]` (moved verbatim from `backend/main.py`)
  - `VALID_SWAP_STYLES: frozenset[str]` (`{"no_swap", "casual", "balanced", "pro"}`)
  - `VALID_SORT_BY: frozenset[str]` (`{"score", "value"}`)
  - `make_meta_payload(*, has_local_save: bool, is_static_pages: bool = False) -> dict[str, Any]`
  - `make_demo_payload(demo_id: str) -> dict[str, Any]` (raises `KeyError` if unknown)
  - `run_optimize_payload(payload: dict[str, Any]) -> dict[str, Any]` (validates exclusivity + `swap_style` + `top_k`, raises `ValueError` on invalid input)
  - `run_upgrades_payload(payload: dict[str, Any]) -> dict[str, Any]` (validates exclusivity + `owned` + `swap_style` + `max_chapter` 1–5 + `sort_by`, raises `ValueError` on invalid input)
- Produces in `backend/save_parser.py`:
  - `cryptography` imported lazily inside `_decrypt_entry` (not at module top level) so importing `save_parser` succeeds without `cryptography`.
  - `parse_save_bytes(buf: bytes, source_label: str = "uploaded.sl2", decrypt_fn: Callable[[bytes], bytes] | None = None) -> dict[str, Any]` — if `decrypt_fn` is passed, `_extract_user_data0` calls it on the raw `IV + CT` entry bytes; otherwise uses `_decrypt_entry` (requiring `cryptography`, raising `RuntimeError` if missing).
- Consumes: `backend/main.py` delegates `get_meta`, `api_get_demo`, `api_optimize`, and `api_upgrades` to `backend/core_api.py`, passing `is_static_pages=False` and keeping exact HTTP status codes and Pydantic validation.

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add tests asserting:
1. `test_core_api_imports_without_cryptography`: temporarily block `cryptography` (and `cryptography.*`) via `unittest.mock.patch.dict(sys.modules, ...)` / fresh import check in a subprocess with an import blocker, verify `import backend.core_api` succeeds and `make_meta_payload(has_local_save=False, is_static_pages=True)` returns `"is_static_pages": True` and `"has_local_save": False`.
2. `test_save_parser_decrypt_fn_and_missing_crypto_error`: using the existing synthetic encrypted `.sl2` builder helper in `tests/test_core.py`, verify `parse_save_bytes(buf, decrypt_fn=...)` returns the exact same `owned`, `equipped`, and `md5_ok=True` as default `parse_save_bytes(buf)`; verify calling `_decrypt_entry(raw)` when `cryptography` is unavailable raises `RuntimeError` mentioning `decrypt_fn` or `cryptography`.
3. `test_core_api_validation_errors`: verify `run_optimize_payload({"mission_id": "a", "arena_id": "b"})` raises `ValueError`, `run_upgrades_payload({"owned": {}, "max_chapter": 9})` raises `ValueError`, `run_upgrades_payload({"owned": {}, "sort_by": "bad"})` raises `ValueError`, `run_optimize_payload({"swap_style": "bad"})` raises `ValueError`, and `make_demo_payload("nope")` raises `KeyError`.

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `python -m unittest tests.test_core -k "core_api or decrypt_fn" -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'backend.core_api'` / unexpected keyword argument `decrypt_fn`).

- [ ] **Step 3: Implement `backend/save_parser.py` lazy crypto & `decrypt_fn`, create `backend/core_api.py`, and update `backend/main.py`**

- In `backend/save_parser.py`: remove the top-level `from cryptography.hazmat.primitives.ciphers ...` import; inside `_decrypt_entry(raw)`, import `Cipher, algorithms, modes` lazily and raise `RuntimeError("cryptography is required when decrypt_fn is not provided.")` on `ImportError`. Thread `decrypt_fn: Callable[[bytes], bytes] | None = None` through `parse_save_bytes` → `_parse_save_bytes_inner` → `_extract_user_data0`. Keep all existing length/alignment/BND4/MD5 checks unchanged.
- In `backend/core_api.py`: move `_make_demo_inventories` / `DEMO_PRESETS` from `backend/main.py`; implement `make_meta_payload`, `make_demo_payload`, `run_optimize_payload`, and `run_upgrades_payload` reusing `ARENA_LIST`, `MISSIONS_LIST`, `ARCHETYPES`, `PRESETS`, `CATALOG`, `DEFAULT_OS_TUNING`, `SWAP_PROFILES`, `optimize_builds`, `compute_shop_upgrades`, `infer_mission_progress`, and `infer_arena_progress`.
- In `backend/main.py`: replace duplicated `DEMO_PRESETS`/payload assembly with calls into `backend/core_api.py` (keep `is_static_pages=False`, keep Pydantic request models and FastAPI `HTTPException` responses identical).

- [ ] **Step 4: Run tests to verify Task 1 passes**

Run: `python -m unittest tests/test_core.py -v`
Expected: PASS (all existing + new tests green).

- [ ] **Step 5: Commit**

```bash
git add backend/core_api.py backend/main.py backend/save_parser.py tests/test_core.py
git commit -m "refactor: extract stdlib core_api and add optional decrypt_fn to save_parser"
```

---

### Task 2: Pyodide Web Worker (`pages/py-worker.js`) & `fetch` Bridge (`pages/pyodide-bridge.js`)

**Files:**
- Create: `pages/py-worker.js`
- Create: `pages/pyodide-bridge.js`
- Test: `tests/test_pages_bridge.js`

**Interfaces:**
- Consumes: `backend/core_api.py` (`make_meta_payload`, `make_demo_payload`, `run_optimize_payload`, `run_upgrades_payload`) and `backend/save_parser.py` (`parse_save_bytes`, `SL2_AES_KEY`).
- Produces in `pages/py-worker.js` (also exporting helpers cleanly when loaded under Node or plain browser):
  - `decryptRawAesCbc(rawBytes, keyBytes, subtle)` → `Promise<Uint8Array>` using the empty-plaintext padding-block trick: validates `rawBytes.length >= 16 + 28 + 16` (`IV_SIZE + CHECKSUM_TAIL + 16`) and `(rawBytes.length - 16) % 16 === 0`; imports raw AES-CBC key; computes `padBlock` with `subtle.encrypt({ name: "AES-CBC", iv: lastBlock }, key, new Uint8Array(0))`; decrypts `concat(ct, padBlock)` with `rawIv`.
  - Worker message protocol:
    - Request: `{ id, action: "meta" | "demo" | "optimize" | "upgrades" | "upload_save", payload }` (for `upload_save`: `{ filename, bytes: Uint8Array }`)
    - Response: `{ id, ok: true, status: 200, data }` or `{ id, ok: false, status: 400|404|500, detail: string }`
    - Startup signal: `{ type: "ready" }` or `{ type: "error", detail: string }`
    - Note: `upload_save` checks `bytes.byteLength <= 100 * 1024 * 1024`, parses the BND4 header to locate `USER_DATA000` (validating bounds), decrypts `USER_DATA000` via `decryptRawAesCbc`, and passes a Python `decrypt_fn` returning that decrypted buffer into `save_parser.parse_save_bytes(buf, source_label=filename, decrypt_fn=...)`.
  - Loads Pyodide from a **pinned** jsDelivr version URL (check current stable release during implementation, e.g. `https://cdn.jsdelivr.net/pyodide/v0.27.5/full/`) and writes `./py/backend/*.py` + `./py/data/*.json` into `/app/backend/` and `/app/data/` in Pyodide's FS, adds `/app` to `sys.path`.
- Produces in `pages/pyodide-bridge.js`:
  - `createApiBridge({ workerFactory, origFetch, origin, onStatus })` (exported for Node testing under `module.exports`, auto-installed on `window.fetch` in browser before `app.js` runs).
  - Intercepts **only** same-origin requests whose pathname starts with `/api/`.
  - Routes:
    - `GET /api/meta` → worker `meta`
    - `GET /api/demo/{id}` → worker `demo` (URL-decoded `id`)
    - `POST /api/optimize` → worker `optimize` (JSON body)
    - `POST /api/upgrades` → worker `upgrades` (JSON body)
    - `POST /api/saves/upload` → validates `FormData` `file` exists and `file.size <= 100 * 1024 * 1024`, sends `upload_save` with `Uint8Array`
    - `GET /api/saves/load` → `404` `{ detail: "Local Steam save scanning is unavailable in the browser. Use Upload .sl2." }`
    - `GET /api/saves/check` → `200` `{ exists: false, mtime: null, size: null }`
  - Queues API requests issued while the worker is still initializing so `init()`'s initial `GET /api/meta` never races.
  - Updates `#saveStatus` with `"Loading Python engine..."` during init, and shows a clear error pill if the worker fails to load.

- [ ] **Step 1: Write failing tests in `tests/test_pages_bridge.js`**

Test using Node's built-in `node:test`, `node:assert`, and `node:crypto` (`webcrypto.subtle`):
1. `decryptRawAesCbc matches Node raw AES-128-CBC (1-block and multi-block ciphertexts)` — encrypt plaintext with `crypto.createCipheriv("aes-128-cbc", key, iv)` using `setAutoPadding(false)` (both 64 bytes and 4096 bytes), decrypt with `decryptRawAesCbc`, assert byte-for-byte equality.
2. `decryptRawAesCbc rejects short and unaligned payloads` — assert rejection for `< 60` bytes and `(len - 16) % 16 !== 0`.
3. `createApiBridge intercepts only same-origin /api/* and leaves other URLs untouched` — assert external CDN URL and `./py/data/parts_data.json` call `origFetch` directly.
4. `createApiBridge queues /api/meta until worker sends ready` — call `bridgeFetch("/api/meta")` before emitting `{ type: "ready" }`, verify it resolves cleanly after ready.
5. `createApiBridge maps local-only endpoints and enforces 100 MB upload limit` — assert `/api/saves/load` returns `404`, `/api/saves/check` returns `{ exists: false, mtime: null, size: null }`, and oversized `FormData` upload returns `400` without forwarding to worker.

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test tests/test_pages_bridge.js`
Expected: FAIL (`Cannot find module '../pages/py-worker.js'` / `pyodide-bridge.js`).

- [ ] **Step 3: Implement `pages/py-worker.js` and `pages/pyodide-bridge.js`**

Implement both files cleanly with zero external npm dependencies. Pin the exact stable Pyodide jsDelivr URL in `pages/py-worker.js`. Ensure worker-side `upload_save` reads the `USER_DATA000` entry offset/size cleanly (matching `save_parser._extract_user_data0`), decrypts with `decryptRawAesCbc`, and validates `save_parser.parse_save_bytes` errors into `400` JSON responses.

- [ ] **Step 4: Run tests to verify Task 2 passes**

Run: `node --test tests/test_pages_bridge.js; node --check pages/py-worker.js; node --check pages/pyodide-bridge.js`
Expected: PASS and exit 0.

- [ ] **Step 5: Commit**

```bash
git add pages/py-worker.js pages/pyodide-bridge.js tests/test_pages_bridge.js
git commit -m "feat: add Pyodide Web Worker and /api fetch bridge with Web Crypto AES-CBC"
```

---

### Task 3: File System Access API Auto-Refresh in Static Pages Mode (`static/app.js`)

**Files:**
- Modify: `static/app.js` (minimal additive changes around `state`, `startSaveWatcher`, `init`)
- Test: `tests/test_app.js`

**Interfaces:**
- Consumes: `state.meta.is_static_pages` (boolean, defaults falsy in local FastAPI mode) and `window.showOpenFilePicker` (optional browser API).
- Produces:
  - `state.saveHandle` (`FileSystemFileHandle | null`, in-memory only).
  - Helper `parseUploadedFile(file, { isAutoWatch = false, sourceMeta = null })` shared by `#fileUpload.onchange`, Chromium picker load, and watcher reloads so `saveSeq` race handling and toast logic stay DRY.
  - When `state.meta.is_static_pages === true`:
    - If `typeof window.showOpenFilePicker === "function"`: `#btnAutoLoad` calls `showOpenFilePicker` (accepting `.sl2`), stores `state.saveHandle`, loads the file, and updates `state.saveMtime = file.lastModified` / `state.saveSize = file.size`. `startSaveWatcher()` polls `state.saveHandle.getFile()` every 6 s when `!document.hidden` and `#watchSave.checked`, never overlapping concurrent checks, and re-parses + re-optimizes (`keepSelection: true`) on change.
    - If `showOpenFilePicker` is unavailable (Firefox/Safari): `#btnAutoLoad` triggers `$("fileUpload").click()`, and `#watchSave` is unchecked + disabled with a clear tooltip explaining Chromium support.
  - When `state.meta.is_static_pages` is falsy: behavior is 100% identical to before.

- [ ] **Step 1: Write failing tests in `tests/test_app.js`**

Add tests covering:
1. `static pages mode with showOpenFilePicker reloads on lastModified/size change` — stub `meta.is_static_pages = true`, `window.showOpenFilePicker`, verify clicking `#btnAutoLoad` parses the file, stores `state.saveHandle`, and `pollStaticSaveWatch()` (or exported watcher tick) triggers re-parse only when `lastModified`/`size` changes, skipping when `document.hidden` or unchecked.
2. `static pages mode without showOpenFilePicker disables watchSave cleanly` — stub `meta.is_static_pages = true` and remove `showOpenFilePicker`, run `init()`, verify `#watchSave.disabled === true`, `#watchSave.checked === false`, and no error is thrown.

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test tests/test_app.js`
Expected: FAIL on the two new tests.

- [ ] **Step 3: Implement static-Pages File System Access API handling in `static/app.js`**

Keep the diff minimal: add `saveHandle: null` to `state`, extract `parseUploadedFile(...)`, wire the `is_static_pages` branch in `init()` (setting concise `#btnAutoLoad` / `#watchSave` titles/labels), and extend `startSaveWatcher()` with an exported single-tick helper `checkWatchedSaveOnce()` so tests invoke it without timers. Also clear `state.saveHandle = null` when loading a Demo preset or uploading via `<input type="file">`.

- [ ] **Step 4: Run tests to verify Task 3 passes**

Run: `node --test tests/test_app.js; node --check static/app.js`
Expected: PASS and exit 0.

- [ ] **Step 5: Commit**

```bash
git add static/app.js tests/test_app.js
git commit -m "feat: support Chromium File System Access auto-refresh in static Pages mode"
```

---

### Task 4: Static Bundle Builder (`scripts/build_pages.py`) & `.gitignore`

**Files:**
- Create: `scripts/build_pages.py`
- Modify: `.gitignore`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces `scripts/build_pages.py`:
  - `RUNTIME_BACKEND_FILES`: `("__init__.py", "arena.py", "core_api.py", "missions.py", "optimizer.py", "save_parser.py", "scoring.py", "stats.py", "upgrades.py")` (explicit allowlist — excludes `main.py` and `__pycache__`)
  - `RUNTIME_DATA_FILES`: `("arena.json", "id_map.json", "missions.json", "parts_data.json")` (excludes `regulation.bin`)
  - `build_pages(out_dir: Path = ROOT / "dist") -> Path`
    - Cleans and recreates `out_dir`.
    - Copies `static/index.html`, `static/style.css`, `static/app.js` → `out_dir/`.
    - Rewrites `/static/` → `./` in `out_dir/index.html` and injects `<script src="./pyodide-bridge.js"></script>` immediately before `<script src="./app.js` (asserts both replacements succeeded so template drift fails loudly).
    - Copies `pages/pyodide-bridge.js` and `pages/py-worker.js` → `out_dir/`.
    - Copies `RUNTIME_BACKEND_FILES` → `out_dir/py/backend/` and `RUNTIME_DATA_FILES` → `out_dir/py/data/`.
    - Writes empty `out_dir/.nojekyll`.
  - Runnable as `python scripts/build_pages.py` (optional `--out` CLI arg not needed — keep it minimal).
- Adds `dist/` to `.gitignore`.

- [ ] **Step 1: Write failing test in `tests/test_core.py`**

Add `test_build_pages_bundle_layout`: calls `build_pages(tmp_path / "dist")` and asserts:
- `index.html`, `style.css`, `app.js`, `pyodide-bridge.js`, `py-worker.js`, `.nojekyll` exist in `dist/`.
- `dist/index.html` contains `./style.css`, `./pyodide-bridge.js` appearing before `./app.js`, and does **not** contain `/static/`.
- All 9 runtime backend `.py` files exist under `dist/py/backend/`, and `main.py` does **not** exist.
- All 4 runtime data `.json` files exist under `dist/py/data/`, and `regulation.bin` does **not** exist.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core -k build_pages -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'scripts.build_pages'`).

- [ ] **Step 3: Implement `scripts/build_pages.py` and add `dist/` to `.gitignore`**

Write `scripts/build_pages.py` using stdlib `pathlib` + `shutil`. Append `dist/` to `.gitignore`.

- [ ] **Step 4: Run test and build script**

Run: `python -m unittest tests.test_core -k build_pages -v; python scripts/build_pages.py`
Expected: PASS and `dist/` generated cleanly.

- [ ] **Step 5: Commit**

```bash
git add scripts/build_pages.py .gitignore tests/test_core.py
git commit -m "feat: add static GitHub Pages bundle builder"
```

---

### Task 5: GitHub Pages Deployment Workflow (`.github/workflows/pages.yml`)

**Files:**
- Create: `.github/workflows/pages.yml`

**Interfaces:**
- Triggers: `push` to `main`, plus `workflow_dispatch`.
- Permissions: `contents: read`, `pages: write`, `id-token: write`.
- Concurrency: `group: pages`, `cancel-in-progress: false`.
- Steps: `actions/checkout@v4` → `actions/setup-python@v5` (`python-version: "3.12"`) → `python scripts/build_pages.py` → `actions/configure-pages@v5` → `actions/upload-pages-artifact@v3` (`path: dist`) → `actions/deploy-pages@v4`.

- [ ] **Step 1: Create `.github/workflows/pages.yml`**

Write the minimal workflow matching the repo's existing `.github/workflows/test.yml` action versions (`checkout@v4`, `setup-python@v5`).

- [ ] **Step 2: Validate YAML syntax**

Run: `python -c "import pathlib, re; t = pathlib.Path('.github/workflows/pages.yml').read_text(encoding='utf-8'); assert 'scripts/build_pages.py' in t and 'upload-pages-artifact@v3' in t and 'deploy-pages@v4' in t and 'path: dist' in t; print('OK')"` (plus `python -c "import yaml; yaml.safe_load(open('.github/workflows/pages.yml'))"` if `PyYAML` is installed).
Expected: `OK` (valid YAML, zero syntax issues).

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/pages.yml
git commit -m "ci: add GitHub Pages deployment workflow"
```

---

### Task 6: Full Verification Against Built `dist/` Under `/ac6-optimizer/`

**Files:**
- Create: `tests/test_pages_e2e.py` (optional Playwright E2E check for the built Pages bundle)

**Interfaces:**
- Serves `dist/` locally under `/ac6-optimizer/` (matching GitHub Pages subpath) using stdlib `http.server`.
- Reuses synthetic encrypted `.sl2` builder logic (from `tests/test_core.py`) to test client-side upload end-to-end inside Chromium with Pyodide.

- [ ] **Step 1: Run existing test suites & syntax checks**

Run:
```powershell
python -m compileall -q backend scripts tests; node --check static/app.js; node --check pages/py-worker.js; node --check pages/pyodide-bridge.js; node --test tests/test_app.js; node --test tests/test_pages_bridge.js; python -m unittest tests/test_core.py -v
```
Expected: All PASS.

- [ ] **Step 2: Run existing local FastAPI E2E smoke test**

Run: `python tests/test_e2e_smoke.py`
Expected: `E2E smoke test PASSED (0 console errors, 0 HTTP >= 400)`.

- [ ] **Step 3: Create and run `tests/test_pages_e2e.py` against `dist/` served under `/ac6-optimizer/`**

In headless Chromium:
1. Open `http://127.0.0.1:<port>/ac6-optimizer/` and wait for Pyodide worker ready + Demo Chapter 1 loaded (`#invCountBadge > 0` and `#topBuildsList .build-card` rendered).
2. Click `#btnOptimize`, switch to `Worthwhile Upgrades` tab and verify upgrade content renders, switch to `Arena` mode and verify `29/F` brief renders.
3. Upload a synthetic encrypted `.sl2` file via `#fileUpload` and verify `#saveStatus` updates cleanly with parts detected and zero MD5 warning (`md5_ok: true`).
4. Assert 0 console errors and 0 HTTP `>= 400` responses (note: Pyodide loads from jsDelivr CDN, so requires internet access when running).

Run: `python tests/test_pages_e2e.py`
Expected: `Pages E2E smoke test PASSED`.

- [ ] **Step 4: Commit**

```bash
git add tests/test_pages_e2e.py
git commit -m "test: add Playwright E2E smoke test for GitHub Pages Pyodide bundle"
```

---

## Self-Review Notes
- **Spec coverage:** `backend/core_api.py` (Task 1), lazy `cryptography` / `decrypt_fn` (Task 1), `pages/py-worker.js` + `pages/pyodide-bridge.js` + Web Crypto raw AES-128-CBC (Task 2), File System Access API auto-refresh & non-Chromium fallback (Task 3), `scripts/build_pages.py` + `.gitignore` `dist/` (Task 4), `.github/workflows/pages.yml` (Task 5), end-to-end verification under `/ac6-optimizer/` + all existing suites (Task 6).
- **One-time manual action for user:** After pushing `main` to GitHub, enable **Settings → Pages → Source: GitHub Actions**.

/* Pyodide Web Worker for running backend/*.py client-side on GitHub Pages. */

const PYODIDE_INDEX_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/";
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;
const IV_SIZE = 0x10;
const CHECKSUM_TAIL = 0x0C + 0x10;

const SL2_AES_KEY = new Uint8Array([
  0xB1, 0x56, 0x87, 0x9F, 0x13, 0x48, 0x97, 0x98,
  0x70, 0x05, 0xC4, 0x87, 0x00, 0xAE, 0xF8, 0x79,
]);

const RUNTIME_BACKEND_FILES = [
  "__init__.py",
  "arena.py",
  "core_api.py",
  "missions.py",
  "optimizer.py",
  "save_parser.py",
  "scoring.py",
  "stats.py",
  "upgrades.py",
];

const RUNTIME_DATA_FILES = [
  "arena.json",
  "id_map.json",
  "missions.json",
  "parts_data.json",
];

/**
 * Decrypt raw unpadded AES-128-CBC (IV || ciphertext) via Web Crypto.
 * Encrypting 0 bytes with IV=lastBlock yields E_K(0x10^16 XOR lastBlock),
 * which unpads cleanly inside subtle.decrypt without any JS AES library.
 */
async function decryptRawAesCbc(rawBytes, keyBytes, subtle) {
  const raw = rawBytes instanceof Uint8Array ? rawBytes : new Uint8Array(rawBytes);
  if (raw.length < IV_SIZE + CHECKSUM_TAIL + 16) {
    throw new Error("USER_DATA payload is too short or corrupted.");
  }
  const iv = raw.subarray(0, IV_SIZE);
  const ct = raw.subarray(IV_SIZE);
  if (ct.length % 16 !== 0) {
    throw new Error("Invalid encrypted payload size (not a multiple of 16 bytes).");
  }
  const key = await subtle.importKey("raw", keyBytes, { name: "AES-CBC" }, false, ["encrypt", "decrypt"]);
  const lastBlock = ct.subarray(ct.length - 16);
  const padBlock = new Uint8Array(await subtle.encrypt({ name: "AES-CBC", iv: lastBlock }, key, new Uint8Array(0)));
  const ctWithPad = new Uint8Array(ct.length + padBlock.length);
  ctWithPad.set(ct, 0);
  ctWithPad.set(padBlock, ct.length);
  const pt = await subtle.decrypt({ name: "AES-CBC", iv }, key, ctWithPad);
  return new Uint8Array(pt);
}

async function decryptUserData0(buf, subtle) {
  if (buf.byteLength < 0x60) {
    throw new Error("Not a valid AC6 save file (truncated BND4 header).");
  }
  if (buf[0] !== 0x42 || buf[1] !== 0x4E || buf[2] !== 0x44 || buf[3] !== 0x34) {
    throw new Error("Not a valid AC6 save file (missing BND4 header).");
  }
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const fileCount = view.getInt32(0x0C, true);
  if (fileCount <= 0 || fileCount > 64) {
    throw new Error(`Invalid BND4 entry count: ${fileCount}.`);
  }
  const sizeBig = view.getBigInt64(0x48, true);
  const dataOff = view.getUint32(0x50, true);
  if (sizeBig <= 0n || sizeBig > BigInt(buf.byteLength) || dataOff < 0x60 || BigInt(dataOff) + sizeBig > BigInt(buf.byteLength)) {
    throw new Error("USER_DATA000 offset/size exceeds file bounds.");
  }
  const raw = buf.subarray(dataOff, dataOff + Number(sizeBig));
  return decryptRawAesCbc(raw, SL2_AES_KEY, subtle);
}

let pyodideReady = null;
let pyodideInitError = null;
let pyDispatch = null;

async function initPyodideRuntime() {
  importScripts(`${PYODIDE_INDEX_URL}pyodide.js`);
  const pyodide = await loadPyodide({ indexURL: PYODIDE_INDEX_URL });

  pyodide.FS.mkdirTree("/app/backend");
  pyodide.FS.mkdirTree("/app/data");

  const fetches = [
    ...RUNTIME_BACKEND_FILES.map(async (f) => {
      const res = await fetch(`./py/backend/${f}`);
      if (!res.ok) throw new Error(`Failed to fetch backend/${f} (HTTP ${res.status})`);
      pyodide.FS.writeFile(`/app/backend/${f}`, await res.text());
    }),
    ...RUNTIME_DATA_FILES.map(async (f) => {
      const res = await fetch(`./py/data/${f}`);
      if (!res.ok) throw new Error(`Failed to fetch data/${f} (HTTP ${res.status})`);
      pyodide.FS.writeFile(`/app/data/${f}`, await res.text());
    }),
  ];
  await Promise.all(fetches);

  pyDispatch = pyodide.runPython(`
import json
import sys
sys.path.insert(0, "/app")

from backend.core_api import (
    make_demo_payload,
    make_meta_payload,
    run_optimize_payload,
    run_upgrades_payload,
)
from backend.save_parser import parse_decrypted_user_data0

def _dispatch(action, payload_json, decrypted_pt=None, filename="uploaded.sl2"):
    try:
        if action == "meta":
            data = make_meta_payload(has_local_save=False, is_static_pages=True)
        elif action == "demo":
            body = json.loads(payload_json)
            if not isinstance(body, dict) or not isinstance(body.get("demo_id"), str):
                return json.dumps({"ok": False, "status": 400, "detail": "demo_id must be a string."})
            try:
                data = make_demo_payload(body["demo_id"])
            except KeyError as exc:
                return json.dumps({"ok": False, "status": 404, "detail": str(exc).strip("'\\"")})
        elif action == "optimize":
            data = run_optimize_payload(json.loads(payload_json))
        elif action == "upgrades":
            data = run_upgrades_payload(json.loads(payload_json))
        elif action == "upload_save":
            pt_bytes = bytes(decrypted_pt.to_py()) if hasattr(decrypted_pt, "to_py") else bytes(decrypted_pt)
            data = parse_decrypted_user_data0(pt_bytes, source_label=filename)
        else:
            return json.dumps({"ok": False, "status": 400, "detail": f"Unknown action: {action}"})
        return json.dumps({"ok": True, "status": 200, "data": data})
    except ValueError as exc:
        return json.dumps({"ok": False, "status": 400, "detail": str(exc)})
    except Exception as exc:
        return json.dumps({"ok": False, "status": 500, "detail": f"{type(exc).__name__}: {exc}"})

_dispatch
`);
  return pyodide;
}

if (typeof self !== "undefined" && typeof module === "undefined") {
  pyodideReady = initPyodideRuntime()
    .then(() => self.postMessage({ type: "ready" }))
    .catch((err) => {
      pyodideInitError = err instanceof Error ? err : new Error(String(err));
      self.postMessage({ type: "error", detail: pyodideInitError.message });
    });

  self.addEventListener("message", async (ev) => {
    const msg = ev.data || {};
    const { id, action, payload } = msg;
    if (id === undefined) return;
    try {
      await pyodideReady;
      if (pyodideInitError) throw pyodideInitError;
      let rawJson;
      if (action === "upload_save") {
        const bytes = payload && payload.bytes instanceof Uint8Array
          ? payload.bytes
          : new Uint8Array(payload && payload.bytes ? payload.bytes : 0);
        if (bytes.byteLength > MAX_UPLOAD_BYTES) {
          self.postMessage({ id, ok: false, status: 400, detail: "File too large (> 100 MB)." });
          return;
        }
        let decryptedPt;
        try {
          decryptedPt = await decryptUserData0(bytes, self.crypto.subtle);
        } catch (err) {
          self.postMessage({ id, ok: false, status: 400, detail: String(err && err.message ? err.message : err) });
          return;
        }
        rawJson = pyDispatch(action, "{}", decryptedPt, (payload && payload.filename) || "uploaded.sl2");
      } else {
        rawJson = pyDispatch(action, JSON.stringify(payload === undefined ? {} : payload));
      }
      const parsed = JSON.parse(rawJson);
      self.postMessage({ id, ...parsed });
    } catch (err) {
      self.postMessage({
        id,
        ok: false,
        status: 500,
        detail: String(err && err.message ? err.message : err),
      });
    }
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    PYODIDE_INDEX_URL,
    MAX_UPLOAD_BYTES,
    SL2_AES_KEY,
    decryptRawAesCbc,
    decryptUserData0,
  };
}

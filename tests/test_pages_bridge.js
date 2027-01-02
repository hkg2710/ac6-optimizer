const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");

const { decryptRawAesCbc, decryptUserData0 } = require("../pages/py-worker.js");
const { createApiBridge } = require("../pages/pyodide-bridge.js");

const SL2_KEY = new Uint8Array([
  0xB1, 0x56, 0x87, 0x9F, 0x13, 0x48, 0x97, 0x98,
  0x70, 0x05, 0xC4, 0x87, 0x00, 0xAE, 0xF8, 0x79,
]);

function encryptRaw(keyBytes, ivBytes, plaintextBytes) {
  const cipher = crypto.createCipheriv("aes-128-cbc", keyBytes, ivBytes);
  cipher.setAutoPadding(false);
  return Buffer.concat([cipher.update(plaintextBytes), cipher.final()]);
}

function makeFakeWorker() {
  const listeners = new Map();
  const sent = [];
  const worker = {
    sent,
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    postMessage(msg) {
      sent.push(msg);
    },
    emit(data) {
      for (const fn of listeners.get("message") || []) fn({ data });
    },
    emitError(err) {
      for (const fn of listeners.get("error") || []) fn(err);
    },
  };
  return worker;
}

test("decryptRawAesCbc matches Node raw AES-128-CBC (min 48B, 64B, and multi-block)", async () => {
  for (const ptLen of [48, 64, 4096]) {
    const iv = crypto.randomBytes(16);
    const pt = crypto.randomBytes(ptLen);
    const ct = encryptRaw(SL2_KEY, iv, pt);
    const raw = new Uint8Array(Buffer.concat([iv, ct]));

    const got = await decryptRawAesCbc(raw, SL2_KEY, crypto.webcrypto.subtle);
    assert.deepEqual(Buffer.from(got), pt, `Mismatch for ptLen=${ptLen}`);
  }
});

test("decryptUserData0 extracts and decrypts USER_DATA000 from BND4 container", async () => {
  const iv = crypto.randomBytes(16);
  const pt = crypto.randomBytes(80);
  const ct = encryptRaw(SL2_KEY, iv, pt);
  const blob = Buffer.concat([iv, ct]);
  const hdr = Buffer.alloc(0x60);
  hdr.write("BND4", 0, "ascii");
  hdr.writeInt32LE(1, 0x0C);
  hdr.writeBigInt64LE(BigInt(blob.length), 0x48);
  hdr.writeUInt32LE(0x60, 0x50);
  const got = await decryptUserData0(new Uint8Array(Buffer.concat([hdr, blob])), crypto.webcrypto.subtle);
  assert.deepEqual(Buffer.from(got), pt);
});

test("decryptRawAesCbc rejects short and unaligned payloads", async () => {
  await assert.rejects(
    () => decryptRawAesCbc(new Uint8Array(48), SL2_KEY, crypto.webcrypto.subtle),
    /too short/i
  );
  await assert.rejects(
    () => decryptRawAesCbc(new Uint8Array(16 + 65), SL2_KEY, crypto.webcrypto.subtle),
    /multiple of 16/i
  );
});

test("createApiBridge intercepts only same-origin /api/* and passes others through", async () => {
  const worker = makeFakeWorker();
  const passthroughCalls = [];
  const origFetch = async (url) => {
    passthroughCalls.push(String(url));
    return new Response("external", { status: 200 });
  };

  const bridgeFetch = createApiBridge({
    workerFactory: () => worker,
    origFetch,
    origin: "https://hkg2710.github.io",
  });

  await bridgeFetch("https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js");
  await bridgeFetch("./py/data/parts_data.json");
  assert.deepEqual(passthroughCalls, [
    "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.js",
    "./py/data/parts_data.json",
  ]);
  assert.equal(worker.sent.length, 0);
});

test("createApiBridge queues /api/meta until worker sends ready", async () => {
  const worker = makeFakeWorker();
  const statuses = [];
  const bridgeFetch = createApiBridge({
    workerFactory: () => worker,
    origFetch: async () => new Response("unexpected", { status: 500 }),
    origin: "https://hkg2710.github.io",
    onStatus: (msg, cls) => statuses.push({ msg, cls }),
  });

  const pending = bridgeFetch("/api/meta");
  assert.equal(worker.sent.length, 0);
  assert.ok(statuses.length >= 1);

  worker.emit({ type: "ready" });
  await new Promise((r) => setImmediate(r));
  assert.equal(worker.sent.length, 1);
  assert.equal(worker.sent[0].action, "meta");

  worker.emit({ id: worker.sent[0].id, ok: true, status: 200, data: { is_static_pages: true } });
  const res = await pending;
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { is_static_pages: true });
});

test("createApiBridge maps local-only endpoints and enforces 100 MB upload limit", async () => {
  const worker = makeFakeWorker();
  const bridgeFetch = createApiBridge({
    workerFactory: () => worker,
    origFetch: async () => new Response("unexpected", { status: 500 }),
    origin: "https://hkg2710.github.io",
  });
  worker.emit({ type: "ready" });

  const loadRes = await bridgeFetch("/api/saves/load");
  assert.equal(loadRes.status, 404);
  const loadJson = await loadRes.json();
  assert.match(loadJson.detail, /upload/i);

  const checkRes = await bridgeFetch("/api/saves/check?path=C%3A%5CAC60000.sl2");
  assert.equal(checkRes.status, 200);
  assert.deepEqual(await checkRes.json(), { exists: false, mtime: null, size: null });

  const fakeFd = {
    get(name) {
      if (name === "file") {
        return { name: "huge.sl2", size: 100 * 1024 * 1024 + 1, arrayBuffer: async () => new ArrayBuffer(0) };
      }
      return null;
    },
  };
  const upRes = await bridgeFetch("/api/saves/upload", { method: "POST", body: fakeFd });
  assert.equal(upRes.status, 400);
  assert.match((await upRes.json()).detail, /100 MB/i);
  assert.equal(worker.sent.length, 0);

  const badFd = { get: (n) => (n === "file" ? "not-a-blob" : null) };
  const badRes = await bridgeFetch("/api/saves/upload", { method: "POST", body: badFd });
  assert.equal(badRes.status, 400);
  assert.equal(worker.sent.length, 0);

  const badDemo = await bridgeFetch("/api/demo/%E0%A4%A");
  assert.equal(badDemo.status, 400);
  assert.equal(worker.sent.length, 0);
});

test("decryptUserData0 rejects malformed BND4 headers and out-of-bounds offsets", async () => {
  await assert.rejects(() => decryptUserData0(new Uint8Array(0x40), crypto.webcrypto.subtle), /truncated/i);
  const badMagic = new Uint8Array(0x60);
  await assert.rejects(() => decryptUserData0(badMagic, crypto.webcrypto.subtle), /BND4/i);
  const badCount = Buffer.alloc(0x60);
  badCount.write("BND4", 0, "ascii");
  badCount.writeInt32LE(0, 0x0C);
  await assert.rejects(() => decryptUserData0(new Uint8Array(badCount), crypto.webcrypto.subtle), /entry count/i);
  const badBounds = Buffer.alloc(0x60);
  badBounds.write("BND4", 0, "ascii");
  badBounds.writeInt32LE(1, 0x0C);
  badBounds.writeBigInt64LE(64n, 0x48);
  badBounds.writeUInt32LE(0x60, 0x50);
  await assert.rejects(() => decryptUserData0(new Uint8Array(badBounds), crypto.webcrypto.subtle), /exceeds file bounds/i);
});

test("createApiBridge rejects invalid JSON, forwards uploads with transfer list, and handles worker crash", async () => {
  const transfers = [];
  const worker = makeFakeWorker();
  worker.postMessage = (msg, transfer) => {
    worker.sent.push(msg);
    transfers.push(transfer || null);
  };
  const bridgeFetch = createApiBridge({
    workerFactory: () => worker,
    origFetch: async () => new Response("unexpected", { status: 500 }),
    origin: "https://hkg2710.github.io",
  });
  worker.emit({ type: "ready" });

  const badJson = await bridgeFetch("/api/optimize", { method: "POST", body: "{broken" });
  assert.equal(badJson.status, 400);
  assert.equal(worker.sent.length, 0);

  const sample = new Uint8Array([1, 2, 3, 4]);
  const fd = { get: (n) => (n === "file" ? { name: "ok.sl2", size: 4, arrayBuffer: async () => sample.buffer } : null) };
  const upPromise = bridgeFetch("/api/saves/upload", { method: "POST", body: fd });
  await new Promise((r) => setImmediate(r));
  assert.equal(worker.sent.length, 1);
  assert.equal(worker.sent[0].action, "upload_save");
  assert.deepEqual(transfers[0], [sample.buffer]);
  worker.emit({ id: worker.sent[0].id, ok: true, status: 200, data: { source: "ok.sl2" } });
  const upRes = await upPromise;
  assert.equal(upRes.status, 200);
  assert.equal((await upRes.json()).source, "ok.sl2");

  const inflight = bridgeFetch("/api/meta");
  worker.emit({ type: "error", detail: "boot failed" });
  const errRes = await inflight;
  assert.equal(errRes.status, 500);
  assert.match((await errRes.json()).detail, /boot failed/);

  const afterFatal = await bridgeFetch("/api/meta");
  assert.equal(afterFatal.status, 500);
  assert.match((await afterFatal.json()).detail, /boot failed/);
});

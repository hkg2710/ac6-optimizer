/* Fetch interceptor bridging /api/* requests to the Pyodide Web Worker. */

(function (globalScope) {
  const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;

  function jsonResponse(body, status = 200) {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }

  function createApiBridge({ workerFactory, origFetch, origin, onStatus }) {
    const worker = workerFactory();
    const pending = new Map();
    const queue = [];
    let nextId = 1;
    let ready = false;
    let fatalError = null;

    if (typeof onStatus === "function") onStatus("Loading Python engine...", "loading");

    function failAll(detail) {
      while (queue.length) {
        const req = queue.shift();
        req.reject(new Error(detail));
      }
      for (const [, req] of pending) {
        req.reject(new Error(detail));
      }
      pending.clear();
    }

    worker.addEventListener("message", (ev) => {
      const msg = ev.data || {};
      if (msg.type === "ready") {
        ready = true;
        if (typeof onStatus === "function") onStatus("Python engine ready", "ok");
        while (queue.length) {
          const item = queue.shift();
          if (item.transfer && item.transfer.length) worker.postMessage(item.msg, item.transfer);
          else worker.postMessage(item.msg);
        }
        return;
      }
      if (msg.type === "error") {
        fatalError = msg.detail || "Failed to initialize Python engine.";
        if (typeof onStatus === "function") onStatus(`Engine error: ${fatalError}`, "warn");
        failAll(fatalError);
        return;
      }
      const entry = pending.get(msg.id);
      if (!entry) return;
      pending.delete(msg.id);
      entry.resolve(msg);
    });

    worker.addEventListener("error", (ev) => {
      const detail = (ev && ev.message) || "Pyodide worker crashed.";
      fatalError = detail;
      if (typeof onStatus === "function") onStatus(`Engine error: ${detail}`, "warn");
      failAll(detail);
    });

    function callWorker(action, payload, transfer) {
      if (fatalError) return Promise.reject(new Error(fatalError));
      const id = nextId++;
      const msg = { id, action, payload };
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        if (ready) {
          if (transfer && transfer.length) worker.postMessage(msg, transfer);
          else worker.postMessage(msg);
        } else {
          queue.push({ msg, transfer, resolve, reject });
        }
      });
    }

    async function handleApi(pathname, opts = {}) {
      const method = String(opts.method || "GET").toUpperCase();
      try {
        if (method === "GET" && pathname === "/api/meta") {
          const r = await callWorker("meta", {});
          return r.ok ? jsonResponse(r.data, 200) : jsonResponse({ detail: r.detail }, r.status || 500);
        }
        if (method === "GET" && pathname.startsWith("/api/demo/")) {
          let demoId;
          try {
            demoId = decodeURIComponent(pathname.slice("/api/demo/".length));
          } catch {
            return jsonResponse({ detail: "Invalid demo preset identifier." }, 400);
          }
          const r = await callWorker("demo", { demo_id: demoId });
          return r.ok ? jsonResponse(r.data, 200) : jsonResponse({ detail: r.detail }, r.status || 404);
        }
        if (method === "POST" && (pathname === "/api/optimize" || pathname === "/api/upgrades")) {
          let payload = {};
          if (opts.body) {
            try {
              payload = typeof opts.body === "string" ? JSON.parse(opts.body) : opts.body;
            } catch {
              return jsonResponse({ detail: "Invalid JSON request body." }, 400);
            }
          }
          const action = pathname === "/api/optimize" ? "optimize" : "upgrades";
          const r = await callWorker(action, payload);
          return r.ok ? jsonResponse(r.data, 200) : jsonResponse({ detail: r.detail }, r.status || 500);
        }
        if (method === "POST" && pathname === "/api/saves/upload") {
          const fd = opts.body;
          const file = fd && typeof fd.get === "function" ? fd.get("file") : null;
          if (!file || typeof file.arrayBuffer !== "function") {
            return jsonResponse({ detail: "No save file provided." }, 400);
          }
          if (file.size > MAX_UPLOAD_BYTES) return jsonResponse({ detail: "File too large (> 100 MB)." }, 400);
          const bytes = new Uint8Array(await file.arrayBuffer());
          const r = await callWorker("upload_save", { filename: file.name || "uploaded.sl2", bytes }, [bytes.buffer]);
          return r.ok ? jsonResponse(r.data, 200) : jsonResponse({ detail: r.detail }, r.status || 400);
        }
        if (method === "GET" && pathname === "/api/saves/load") {
          return jsonResponse(
            { detail: "Local Steam save scanning is unavailable in the browser. Use Upload .sl2." },
            404
          );
        }
        if (method === "GET" && pathname === "/api/saves/check") {
          return jsonResponse({ exists: false, mtime: null, size: null }, 200);
        }
        return jsonResponse({ detail: `Unsupported API route: ${method} ${pathname}` }, 404);
      } catch (err) {
        return jsonResponse({ detail: String(err && err.message ? err.message : err) }, 500);
      }
    }

    return function bridgeFetch(input, opts) {
      const urlStr = input && typeof input === "object" && "url" in input ? input.url : String(input);
      let parsed;
      try {
        parsed = new URL(urlStr, origin);
      } catch {
        return origFetch(input, opts);
      }
      if (parsed.origin === origin && parsed.pathname.startsWith("/api/")) {
        return handleApi(parsed.pathname, opts);
      }
      return origFetch(input, opts);
    };
  }

  if (typeof window !== "undefined" && typeof module === "undefined") {
    const origFetch = window.fetch.bind(window);
    window.fetch = createApiBridge({
      workerFactory: () => new Worker("./py-worker.js"),
      origFetch,
      origin: window.location.origin,
      onStatus: (msg, cls) => {
        const el = document.getElementById("saveStatus");
        if (!el) return;
        if (
          el.textContent === "Loading..." ||
          el.textContent === "Loading Python engine..." ||
          msg.startsWith("Loading") ||
          msg.startsWith("Engine error")
        ) {
          el.textContent = msg;
          el.className = cls === "warn" ? "status-pill warn" : (cls === "ok" ? "status-pill ok" : "status-pill");
        }
      },
    });
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { createApiBridge };
  } else {
    globalScope.createApiBridge = createApiBridge;
  }
})(typeof self !== "undefined" ? self : globalThis);

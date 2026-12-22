"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

function makeMockElement(id = "") {
  return {
    id,
    textContent: "",
    innerHTML: "",
    value: "",
    checked: false,
    disabled: false,
    className: "",
    classList: {
      add() {},
      remove() {},
      contains() { return false; },
    },
    append() {},
    appendChild() {},
    querySelector() { return makeMockElement(); },
    querySelectorAll() { return []; },
  };
}

function setupGlobals(storageData = {}) {
  const store = new Map(Object.entries(storageData));
  global.localStorage = {
    getItem(k) { return store.has(k) ? store.get(k) : null; },
    setItem(k, v) { store.set(k, String(v)); },
  };
  const elements = new Map();
  global.document = {
    hidden: false,
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, makeMockElement(id));
      return elements.get(id);
    },
    createElement(tag) { return makeMockElement(tag); },
    querySelectorAll() { return []; },
  };
  global.fetch = async () => ({
    ok: true,
    json: async () => ({ builds: [], error: "stub" }),
  });
  return { store, elements };
}

test("renderLoadBar shows real percentage above 100% while capping bar width", () => {
  const { elements } = setupGlobals();
  const app = require("../static/app.js");
  assert.equal(elements.get("saveStatus"), undefined);
  const html = app.renderLoadBar("Legs Load", 10800, 10000);
  assert.match(html, /\(108%\)/);
  assert.match(html, /width:100%/);
  assert.match(html, /bar-fill over/);

  const okHtml = app.renderLoadBar("Legs Load", 5000, 10000);
  assert.match(okHtml, /\(50%\)/);
  assert.match(okHtml, /width:50%/);
});

test("fmtDeltaCell respects higherBetter=false for lower-is-better stats", () => {
  setupGlobals();
  const app = require("../static/app.js");
  assert.match(app.fmtDeltaCell(-0.25, 2, false), /class="num good">-0\.25/);
  assert.match(app.fmtDeltaCell(0.25, 2, false), /class="num bad">\+0\.25/);
  assert.match(app.fmtDeltaCell(0.005, 2, true), />0</);
  assert.match(app.fmtDeltaCell(null, 0, true), />—</);
});

test("applySaveData restores localStorage OS tuning when leaving empty save", () => {
  const savedOs = JSON.stringify({
    kinetic: 4,
    explosive: 1,
    energy: 2,
    melee: 3,
    direct_hit: 2,
    mitigation: 5,
    weapon_bay: true,
    expansions: ["ASSAULT ARMOR"],
  });
  setupGlobals({ ac6_opt_os: savedOs });
  const app = require("../static/app.js");

  app.state.meta = {
    catalog: {
      Legs: [{ name: "LG-011 MELANDER", legType: "Bipedal" }, { name: "LG-022T BORNEMISSZA", legType: "Tank" }],
      Expansion: [{ name: "ASSAULT ARMOR" }, { name: "PULSE ARMOR" }],
    },
    leg_types: ["Bipedal", "Tank"],
    presets: [{ id: "pve_auto", label: "Auto", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    missions: [],
    chapters: [1],
  };
  app.state.legTypes = new Set(["Bipedal", "Tank"]);
  app.state.legMeta = new Map(app.state.meta.catalog.Legs.map((p) => [p.name, p.legType]));

  // Peeking at a fresh save clears in-memory view without wiping localStorage
  app.applySaveData({
    source: "fresh.sl2",
    md5_ok: true,
    os_status: "empty",
    os_message: "",
    unique_parts_count: 1,
    owned: { legs: ["LG-011 MELANDER"], expansion: [] },
  });
  assert.equal(app.state.osTuning.kinetic, 0);
  assert.equal(app.state.osTuning.weapon_bay, false);
  assert.deepEqual(app.state.osTuning.expansions, []);

  // Returning to a non-empty save must restore stored endgame OS settings
  app.applySaveData({
    source: "main.sl2",
    md5_ok: true,
    os_status: "present_manual",
    os_message: "",
    unique_parts_count: 2,
    owned: { legs: ["LG-011 MELANDER", "LG-022T BORNEMISSZA"], expansion: [] },
  });
  assert.equal(app.state.osTuning.kinetic, 4);
  assert.equal(app.state.osTuning.melee, 3);
  assert.equal(app.state.osTuning.weapon_bay, true);
  assert.deepEqual(app.state.osTuning.expansions, ["ASSAULT ARMOR"]);
  assert.deepEqual(app.state.saveData.owned.expansion, ["ASSAULT ARMOR"]);

  // Parsed OsReinforce populates in-memory view without overwriting localStorage
  app.applySaveData({
    source: "parsed.sl2",
    md5_ok: true,
    os_status: "parsed",
    os_message: "Auto-loaded OS Tuning from save",
    os_tuning: {
      kinetic: 0,
      explosive: 0,
      energy: 0,
      melee: 2,
      direct_hit: 0,
      mitigation: 1,
      weapon_bay: true,
      expansions: ["PULSE ARMOR"],
    },
    unique_parts_count: 2,
    owned: { legs: ["LG-011 MELANDER"], expansion: [] },
  });
  assert.equal(app.state.osTuning.kinetic, 0);
  assert.equal(app.state.osTuning.melee, 2);
  assert.equal(app.state.osTuning.mitigation, 1);
  assert.equal(app.state.osTuning.weapon_bay, true);
  assert.deepEqual(app.state.osTuning.expansions, ["PULSE ARMOR"]);
  assert.deepEqual(app.state.saveData.owned.expansion, ["PULSE ARMOR"]);
  assert.equal(JSON.parse(global.localStorage.getItem("ac6_opt_os")).kinetic, 4);
});

test("applySlotLock and excludePart resolve Tank/booster and lock/exclude conflicts", () => {
  setupGlobals();
  const app = require("../static/app.js");
  app.state.meta = {
    catalog: {
      Legs: [{ name: "LG-011 MELANDER", legType: "Bipedal" }, { name: "LG-022T BORNEMISSZA", legType: "Tank" }],
      Expansion: [],
    },
    leg_types: ["Bipedal", "Tank"],
  };
  app.state.legMeta = new Map(app.state.meta.catalog.Legs.map((p) => [p.name, p.legType]));
  app.state.legTypes = new Set(["Bipedal"]);
  app.state.saveData = {
    owned: {
      legs: ["LG-011 MELANDER", "LG-022T BORNEMISSZA"],
      booster: ["ALULA/21E"],
      rightArm: ["RF-024 TURNER"],
    },
  };
  app.state.locked = { booster: "ALULA/21E" };
  app.state.excluded = new Set(["LG-022T BORNEMISSZA"]);

  const lockRes = app.applySlotLock("legs", "LG-022T BORNEMISSZA");
  assert.equal(lockRes.ok, true);
  assert.equal(app.state.excluded.has("LG-022T BORNEMISSZA"), false);
  assert.equal(app.state.legTypes.has("Tank"), true);
  assert.equal(app.state.locked.booster, undefined);

  assert.equal(app.excludePart("LG-022T BORNEMISSZA"), true);
  assert.equal(app.state.locked.legs, undefined);
});

test("init falls back to demo chapter1 when has_local_save is false", async () => {
  const { elements } = setupGlobals();
  const calls = [];
  global.setInterval = () => 0;
  global.setTimeout = () => 0;
  global.clearTimeout = () => {};
  global.fetch = async (url) => {
    calls.push(url);
    if (url === "/api/meta") {
      return {
        ok: true,
        json: async () => ({
          has_local_save: false,
          presets: [{ id: "pve_auto", label: "Auto", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
          archetypes: [],
          leg_types: ["Bipedal"],
          catalog: { Legs: [{ name: "LG-011 MELANDER", legType: "Bipedal" }], Expansion: [] },
          chapters: [1],
          missions: [],
          demo_presets: [{ id: "chapter1", label: "Demo" }],
        }),
      };
    }
    if (url === "/api/demo/chapter1") {
      return {
        ok: true,
        json: async () => ({
          source: "Demo",
          is_demo: true,
          md5_ok: true,
          unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] },
          equipped: null,
          os_status: "demo",
          os_message: "",
          warnings: [],
        }),
      };
    }
    return { ok: true, json: async () => ({ builds: [], error: "stub" }) };
  };
  const app = require("../static/app.js");
  await app.init();
  assert.equal(elements.get("demoSelect").value, "chapter1");
  assert.equal(calls.includes("/api/saves/load"), false);
  assert.equal(calls.includes("/api/demo/chapter1"), true);
});

test("auto-refresh keeps the selected build instead of resetting to #1", async () => {
  setupGlobals();
  const mk = (leg) => ({ build: { legs: leg, head: "H" }, stats: {}, reasons: [] });
  const builds = [mk("A"), mk("B"), mk("C")];
  global.fetch = async () => ({ ok: true, json: async () => ({ builds: [builds[1], builds[2], builds[0]] }) });
  const app = require("../static/app.js");
  app.state.saveData = { owned: {} };
  app.state.lastResults = { builds };
  app.state.selectedRank = 2; // user picked build C

  await app.runOptimize({ keepSelection: true });
  assert.equal(app.state.selectedRank, 1); // C moved to index 1 in the new results

  app.state.selectedRank = 1; // B is now selected
  await app.runOptimize({ keepSelection: false });
  assert.equal(app.state.selectedRank, 0); // manual re-optimize still resets
});

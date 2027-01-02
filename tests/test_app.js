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

test("switchTargetMode toggles exclusively between mission_id and arena_id payloads", async () => {
  setupGlobals();
  const payloads = [];
  global.fetch = async (url, opts) => {
    if (url === "/api/optimize") payloads.push(JSON.parse(opts.body));
    return { ok: true, json: async () => ({ builds: [], mission: null, arena: null }) };
  };
  const app = require("../static/app.js");
  app.state.meta = {
    presets: [{ id: "pve_auto", label: "Auto", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    missions: [{ id: "m1", chapter: 1, code: "M01", name: "Test", ng_cycle: "NG", preset_base: "pve_auto", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    arena: [
      { id: "arena_100", arena_id: 100, category: "records", rank_label: "29/F", pilot_name: "Rummy", ac_name: "MAD STOMP", preset_base: "pve_boss", weights: { ap: 55, speed: 75, stagger: 90, damage: 90, en: 70, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, preferred_archetypes: [] },
      { id: "arena_101", arena_id: 101, category: "records", rank_label: "28/F", pilot_name: "Dunham", ac_name: "BURN PICKAXE", preset_base: "pve_boss", weights: { ap: 55, speed: 75, stagger: 90, damage: 90, en: 70, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, preferred_archetypes: [] },
    ],
  };
  app.state.saveData = { owned: {} };
  app.state.missionId = "m1";
  app.state.arenaId = "arena_101";

  app.switchTargetMode("arena", { triggerOptimize: false });
  assert.equal(app.state.targetMode, "arena");
  assert.equal(app.state.upgradesDirty, true);
  await app.runOptimize();
  assert.equal(payloads.at(-1).arena_id, "arena_101");
  assert.equal(payloads.at(-1).mission_id, null);

  app.switchTargetMode("campaign", { triggerOptimize: false });
  assert.equal(app.state.targetMode, "campaign");
  await app.runOptimize();
  assert.equal(payloads.at(-1).mission_id, "m1");
  assert.equal(payloads.at(-1).arena_id, null);
});

test("applySaveData preserves Arena mode on auto-refresh", () => {
  setupGlobals();
  const app = require("../static/app.js");
  app.state.meta = {
    catalog: { Expansion: [], Legs: [] },
    presets: [{ id: "pve_boss", label: "Boss", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    missions: [],
    arena: [
      { id: "arena_100", arena_id: 100, category: "records", rank_label: "29/F", pilot_name: "Rummy", ac_name: "MAD STOMP", preset_base: "pve_boss", weights: { ap: 55, speed: 75, stagger: 90, damage: 90, en: 70, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, preferred_archetypes: [] },
      { id: "arena_104", arena_id: 104, category: "records", rank_label: "25/E", pilot_name: "Maeterlinck", ac_name: "INFECTION", preset_base: "pve_shield", weights: { ap: 55, speed: 72, stagger: 85, damage: 90, en: 72, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, preferred_archetypes: [] },
    ],
  };
  app.state.targetMode = "arena";
  app.state.arenaSelectionMode = "auto";
  app.state.arenaId = "arena_100";

  app.applySaveData({
    source: "test.sl2",
    md5_ok: true,
    owned: { legs: [] },
    owned_counts: {},
    unique_parts_count: 0,
    os_status: "demo",
    arena_progress: {
      detection_mode: "save_flags",
      cleared_arena_ids: ["arena_100"],
      records_cleared: 1,
      records_total: 29,
      analysis_cleared: 0,
      analysis_total: 12,
      recommended_arena_id: "arena_104",
      candidate_arena_ids: ["arena_104"],
      note: "1/29 cleared",
    },
  }, { isAutoWatch: true });

  assert.equal(app.state.targetMode, "arena");
  assert.equal(app.state.arenaId, "arena_104");
});

test("renderArenaDropdown marks cleared Arena fights", () => {
  const { elements } = setupGlobals();
  const app = require("../static/app.js");
  const sel = elements.get("missionSelect") || global.document.getElementById("missionSelect");
  sel.children = [];
  global.document.createElement = (tag) => {
    const el = makeMockElement(tag);
    el.children = [];
    el.appendChild = (c) => el.children.push(c);
    return el;
  };
  sel.appendChild = (c) => sel.children.push(c);
  app.state.meta = {
    arena: [
      { id: "arena_100", arena_id: 100, category: "records", rank_label: "29/F", pilot_name: "Rummy", ac_name: "MAD STOMP" },
      { id: "arena_101", arena_id: 101, category: "records", rank_label: "28/F", pilot_name: "Dunham", ac_name: "BURN PICKAXE" },
    ],
  };
  app.state.arenaProgress = { cleared_arena_ids: ["arena_100"] };
  app.renderArenaDropdown();
  const texts = sel.children.flatMap((g) => g.children.map((o) => o.textContent));
  assert.ok(texts.some((t) => t.includes("29/F") && t.includes("✓")));
  assert.ok(texts.some((t) => t.includes("28/F") && !t.includes("✓")));
});

test("renderSliders and renderPresets stay Arena-aware with stale missionId", () => {
  const { elements } = setupGlobals();
  global.document.createElement = (tag) => {
    const el = makeMockElement(tag);
    el.children = [];
    el.appendChild = (c) => el.children.push(c);
    el.inputs = {};
    el.querySelector = (sel) => {
      if (sel === "input") {
        if (!el.inputs.in) el.inputs.in = makeMockElement("input");
        return el.inputs.in;
      }
      if (!el.inputs.span) el.inputs.span = makeMockElement("span");
      return el.inputs.span;
    };
    return el;
  };
  const app = require("../static/app.js");
  app.state.meta = {
    presets: [{ id: "pve_boss", label: "Boss", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    missions: [{ id: "m1", chapter: 1, code: "M01", name: "Stale", ng_cycle: "NG", preset_base: "pve_auto", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    arena: [{ id: "arena_104", arena_id: 104, category: "records", rank_label: "25/E", pilot_name: "Maeterlinck", ac_name: "INFECTION", preset_base: "pve_shield", weights: { ap: 55, speed: 72, stagger: 85, damage: 90, en: 72, stability: 60 } }],
  };
  app.state.targetMode = "arena";
  app.state.missionId = "m1"; // stale Campaign selection
  app.state.arenaId = null; // Arena Free Mode
  app.state.arenaSelectionMode = "auto";
  app.state.useMissionPreset = true;
  app.state.customWeightsModified = false;

  const grid = global.document.getElementById("presetGrid");
  grid.children = [];
  grid.appendChild = (c) => grid.children.push(c);
  app.renderPresets();
  grid.children[0].onclick();
  assert.equal(app.state.useMissionPreset, true);
  assert.equal(app.state.arenaSelectionMode, "auto");

  // With an Arena opponent selected, dragging a slider updates Arena status (not Campaign)
  app.state.arenaId = "arena_104";
  app.state.useMissionPreset = true;
  app.state.customWeightsModified = false;
  app.state.arenaProgress = { detection_mode: "save_flags", records_cleared: 4, records_total: 29, analysis_cleared: 0, analysis_total: 12, note: "arena" };
  const wrap = global.document.getElementById("weightSliders");
  wrap.children = [];
  wrap.appendChild = (c) => wrap.children.push(c);
  app.renderSliders();
  wrap.children[0].inputs.in.value = "80";
  wrap.children[0].inputs.in.oninput();
  assert.equal(app.state.customWeightsModified, true);
  assert.match(elements.get("missionStatusBadge").textContent, /Arena/);
});

test("switchTargetMode clears archetype filter and hides stale brief card", () => {
  const { elements } = setupGlobals();
  const card = global.document.getElementById("missionBriefCard");
  let hiddenAdded = false;
  card.classList.add = (cls) => { if (cls === "hidden") hiddenAdded = true; };
  const app = require("../static/app.js");
  app.state.meta = {
    presets: [{ id: "pve_auto", label: "Auto", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    missions: [],
    arena: [{ id: "arena_100", arena_id: 100, category: "records", rank_label: "29/F", pilot_name: "Rummy", ac_name: "MAD STOMP", preset_base: "pve_boss", weights: { ap: 55, speed: 75, stagger: 90, damage: 90, en: 70, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, preferred_archetypes: [] }],
  };
  app.state.archetype = "pulse_breaker";
  global.document.getElementById("archetypeSelect").value = "pulse_breaker";
  app.switchTargetMode("arena", { triggerOptimize: false });
  assert.equal(app.state.archetype, "");
  assert.equal(elements.get("archetypeSelect").value, "");
  assert.equal(hiddenAdded, true);
});

test("renderArenaBrief escapes HTML, shows curated chip, and hides zero OST chips", () => {
  const { elements } = setupGlobals();
  const app = require("../static/app.js");
  app.renderArenaBrief({
    id: "arena_109",
    category: "records",
    rank_label: "20/D",
    pilot_name: "<script>bad</script>",
    ac_name: "RECONFIG",
    loadout_source: "curated",
    first_reward_cash: 56000,
    rematch_reward_cash: 28000,
    first_reward_os_exp: 0,
    enemy_loadout: { rightArm: "VP-66EG" },
    enemy_stats: { ap: 9000, attitudeStability: 1600, boostSpeed: 320, legType: "Bipedal", weightClass: "Midweight", totalWeight: 68000, effectiveAPKinetic: 10000, effectiveAPEnergy: 9500, effectiveAPExplosive: 9800, weakestDefense: "Energy" },
    tactical_summary: "Watch the shield.",
    preferred_archetypes: ["mid_kinetic"],
  });
  const html = elements.get("missionBriefCard").innerHTML;
  assert.ok(!html.includes("<script>"));
  assert.ok(html.includes("&lt;script&gt;"));
  assert.ok(html.includes("Curated Loadout"));
  assert.ok(!html.includes("OST:"));
  assert.ok(html.includes("VP-66EG"));
  assert.ok(html.includes("Weak vs Energy"));
});

test("swapStyle persists across auto-refresh and is sent in optimize payload", async () => {
  const { store } = setupGlobals({ ac6_swap_style: "no_swap" });
  const payloads = [];
  global.fetch = async (url, opts) => {
    if (url === "/api/optimize") payloads.push(JSON.parse(opts.body));
    return { ok: true, json: async () => ({ builds: [] }) };
  };
  const app = require("../static/app.js");
  app.loadSwapStyleFromStorage();
  assert.equal(app.state.swapStyle, "no_swap");
  app.state.meta = { catalog: { Expansion: [], Legs: [] }, presets: [{ id: "pve_auto", label: "Auto", description: "", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }], missions: [], arena: [] };
  app.applySaveData({
    source: "test.sl2",
    md5_ok: true,
    owned: { legs: [], expansion: [] },
    owned_counts: {},
    unique_parts_count: 0,
    os_status: "parsed",
    os_tuning: { weapon_bay: true },
  }, { isAutoWatch: true });
  assert.equal(app.state.swapStyle, "no_swap");
  assert.equal(store.get("ac6_swap_style"), "no_swap");
  await app.runOptimize();
  assert.equal(payloads.at(-1).swap_style, "no_swap");
});

test("audit fixes: no_swap locks, osTuning leak reset, selectArena(null) weights, auto-watch custom weights, expansion count, missing rec IDs", async () => {
  const { elements, store } = setupGlobals();
  const app = require("../static/app.js");
  app.state.meta = {
    presets: [
      { id: "pve_auto", label: "Auto", description: "", weights: { ap: 60, speed: 65, stagger: 85, damage: 90, en: 70, stability: 60 } },
      { id: "pve_boss", label: "Boss", description: "", weights: { ap: 40, speed: 75, stagger: 95, damage: 95, en: 65, stability: 50 } },
    ],
    archetypes: [],
    swap_styles: [{ id: "no_swap", label: "No Swap" }, { id: "balanced", label: "Balanced" }],
    leg_types: ["Bipedal", "Tetrapod"],
    catalog: { Expansion: [{ name: "PULSE ARMOR" }, { name: "ASSAULT ARMOR" }] },
    missions: [{ id: "m1", order: 1, chapter: 1, code: "M1", name: "M1", ng_cycle: "NG", preset_base: "pve_auto", weights: { ap: 50, speed: 50, stagger: 50, damage: 50, en: 50, stability: 50 } }],
    arena: [{ id: "a1", order: 1, category: "records", rank_label: "29/F", pilot_name: "P", ac_name: "A", preset_base: "pve_boss", weights: { ap: 10, speed: 20, stagger: 30, damage: 40, en: 50, stability: 60 }, enemy_loadout: {}, enemy_stats: {}, threat_flags: [], tactical_summary: "" }],
  };
  app.state.legTypes = new Set(["Bipedal", "Tetrapod"]);
  app.state.preset = "pve_auto";
  app.state.weights = { ...app.state.meta.presets[0].weights };
  app.state.legMeta = new Map([["LG-011", "Bipedal"]]);
  app.state.unitMeleeDesc = new Map();
  app.state.targetMode = "campaign";
  global.fetch = async () => ({ ok: true, json: async () => ({ builds: [] }) });

  // 1. osTuning does not leak from parsed save into demo when localStorage is empty
  store.clear();
  app.applySaveData({
    source: "real.sl2",
    is_demo: false,
    md5_ok: true,
    owned: { rightArm: ["ZIM"], leftArm: [], rightBack: [], leftBack: [], head: [], core: [], arms: [], legs: ["LG-011"], booster: ["P04"], fcs: [], generator: [], expansion: [] },
    owned_counts: {},
    unique_parts_count: 3,
    os_status: "parsed",
    os_tuning: { kinetic: 5, weapon_bay: true, expansions: ["ASSAULT ARMOR"] },
    mission_progress: { recommended_mission_id: "m1" },
    arena_progress: { recommended_arena_id: "a1" },
  });
  assert.equal(app.state.osTuning.kinetic, 5);
  assert.equal(app.state.osTuning.weapon_bay, true);

  // 2. no_swap hides arm weapons on back slots
  app.state.swapStyle = "no_swap";
  assert.equal(app.getSlotOptions("rightBack").includes("ZIM"), false);
  app.state.swapStyle = "balanced";
  assert.equal(app.getSlotOptions("rightBack").includes("ZIM"), true);

  // 3. syncManualExpansions updates unique_parts_count and #invCountBadge
  app.state.osTuning.expansions = ["PULSE ARMOR"];
  app.syncManualExpansions();
  assert.equal(app.state.saveData.unique_parts_count, 4);
  assert.equal(elements.get("invCountBadge").textContent, "4");

  // 4. Switching to Demo with empty localStorage resets osTuning to defaults
  app.applySaveData({
    source: "Demo",
    is_demo: true,
    md5_ok: true,
    owned: { rightArm: ["ZIM"], leftArm: [], rightBack: [], leftBack: [], head: [], core: [], arms: [], legs: ["LG-011"], booster: ["P04"], fcs: [], generator: [], expansion: ["PULSE ARMOR"] },
    owned_counts: {},
    unique_parts_count: 4,
    os_status: "demo",
    mission_progress: null,
    arena_progress: null,
  });
  assert.equal(app.state.osTuning.kinetic, 0);
  assert.equal(app.state.osTuning.weapon_bay, false);
  assert.deepEqual(app.state.osTuning.expansions, []);
  // 5. Missing recommended IDs clear stale missionId / arenaId
  assert.equal(app.state.missionId, null);
  assert.equal(app.state.arenaId, null);

  // 6. selectArena(null) resets weights back to preset_base defaults
  app.selectArena("a1", { triggerOptimize: false });
  assert.equal(app.state.weights.ap, 10);
  app.selectArena(null, { triggerOptimize: false });
  assert.equal(app.state.weights.ap, 40);

  // 7. Auto-watch preserves customWeightsModified edits
  app.selectMission("m1", { mode: "auto", triggerOptimize: false });
  app.state.customWeightsModified = true;
  app.state.weights.ap = 95;
  app.applySaveData({
    source: "real.sl2",
    is_demo: false,
    md5_ok: true,
    owned: { rightArm: [], leftArm: [], rightBack: [], leftBack: [], head: [], core: [], arms: [], legs: ["LG-011"], booster: ["P04"], fcs: [], generator: [], expansion: [] },
    owned_counts: {},
    unique_parts_count: 2,
    os_status: "demo",
    mission_progress: { recommended_mission_id: "m1" },
    arena_progress: { recommended_arena_id: "a1" },
  }, { isAutoWatch: true });
  assert.equal(app.state.weights.ap, 95);
  assert.equal(app.state.customWeightsModified, true);

  // 8. switchTargetMode to target-less mode resets weights back to preset defaults
  app.state.missionId = null;
  app.state.arenaId = "a1";
  app.state.targetMode = "arena";
  app.state.weights.ap = 10;
  app.state.preset = "pve_boss";
  app.switchTargetMode("campaign", { triggerOptimize: false });
  assert.equal(app.state.weights.ap, 40);

  // 9. runOptimize network error clears stale lastResults
  app.state.lastResults = { builds: [{ rank: 1, build: {} }] };
  global.fetch = async () => { throw new Error("boom"); };
  await app.runOptimize();
  assert.equal(app.state.lastResults, null);
  assert.equal(app.state.upgradesDirty, true);
});

test("static pages mode with showOpenFilePicker reloads on lastModified/size change", async () => {
  const { elements } = setupGlobals();
  global.setInterval = () => 0;
  global.setTimeout = () => 0;
  global.clearTimeout = () => {};
  const uploadCalls = [];
  let fakeFile = { name: "AC60000.sl2", lastModified: 1000, size: 512 };
  const fakeHandle = { async getFile() { return fakeFile; } };
  global.window = {
    showOpenFilePicker: async () => [fakeHandle],
  };
  global.FormData = class {
    constructor() { this.map = new Map(); }
    append(k, v) { this.map.set(k, v); }
    get(k) { return this.map.get(k); }
  };
  global.fetch = async (url, opts) => {
    if (url === "/api/meta") {
      return {
        ok: true,
        json: async () => ({
          has_local_save: false,
          is_static_pages: true,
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
          source: "Demo", is_demo: true, md5_ok: true, unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
          os_status: "demo", os_message: "", warnings: [],
        }),
      };
    }
    if (url === "/api/saves/upload") {
      const f = opts.body.get("file");
      uploadCalls.push({ name: f.name, lastModified: f.lastModified, size: f.size });
      return {
        ok: true,
        json: async () => ({
          source: f.name, is_demo: false, md5_ok: true, unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
          os_status: "demo", os_message: "", warnings: [],
        }),
      };
    }
    return { ok: true, json: async () => ({ builds: [], error: "stub" }) };
  };

  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");
  await app.init();
  assert.equal(elements.get("watchSave").disabled, false);
  elements.get("watchSave").checked = true;

  await elements.get("btnAutoLoad").onclick();
  assert.equal(app.state.saveHandle, fakeHandle);
  assert.equal(uploadCalls.length, 1);

  // Unchanged file does not trigger reload
  await app.checkWatchedSaveOnce();
  assert.equal(uploadCalls.length, 1);

  // Hidden tab skips reload
  fakeFile = { name: "AC60000.sl2", lastModified: 2000, size: 512 };
  global.document.hidden = true;
  await app.checkWatchedSaveOnce();
  assert.equal(uploadCalls.length, 1);

  // Visible tab with updated timestamp triggers reload
  global.document.hidden = false;
  await app.checkWatchedSaveOnce();
  assert.equal(uploadCalls.length, 2);
  assert.equal(uploadCalls[1].lastModified, 2000);

  // Size-only change triggers reload
  fakeFile = { name: "AC60000.sl2", lastModified: 2000, size: 768 };
  await app.checkWatchedSaveOnce();
  assert.equal(uploadCalls.length, 3);
  assert.equal(uploadCalls[2].size, 768);

  // Concurrent checkWatchedSaveOnce calls do not overlap getFile()
  let getFileCalls = 0;
  let releaseGetFile = null;
  fakeHandle.getFile = () => {
    getFileCalls++;
    return new Promise((r) => {
      releaseGetFile = () => r({ name: "AC60000.sl2", lastModified: 2000, size: 768 });
    });
  };
  const p1 = app.checkWatchedSaveOnce();
  const p2 = app.checkWatchedSaveOnce();
  assert.equal(getFileCalls, 1);
  releaseGetFile();
  await Promise.all([p1, p2]);
});

test("static pages mode without showOpenFilePicker disables watchSave cleanly", async () => {
  const { elements } = setupGlobals();
  global.setInterval = () => 0;
  global.setTimeout = () => 0;
  global.clearTimeout = () => {};
  global.window = {};
  global.fetch = async (url) => {
    if (url === "/api/meta") {
      return {
        ok: true,
        json: async () => ({
          has_local_save: false,
          is_static_pages: true,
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
          source: "Demo", is_demo: true, md5_ok: true, unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
          os_status: "demo", os_message: "", warnings: [],
        }),
      };
    }
    return { ok: true, json: async () => ({ builds: [], error: "stub" }) };
  };

  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");
  const watchLabel = makeMockElement("watchLabel");
  elements.get("watchSave");
  global.document.getElementById("watchSave").parentElement = watchLabel;
  await app.init();
  assert.equal(elements.get("watchSave").disabled, true);
  assert.equal(elements.get("watchSave").checked, false);
  assert.match(watchLabel.title, /Chrome\/Edge/);
  assert.equal(elements.get("btnAutoLoad").textContent, "Pick .sl2");

  let clicked = false;
  elements.get("fileUpload").click = () => { clicked = true; };
  await elements.get("btnAutoLoad").onclick();
  assert.equal(clicked, true);
});

test("watch .sl2 commits saveHandle atomically and preserves previous handle on failure", async () => {
  const { elements } = setupGlobals();
  global.setInterval = () => 0;
  global.setTimeout = () => 0;
  global.clearTimeout = () => {};
  const handleA = { id: "A", async getFile() { return { name: "A.sl2", lastModified: 100, size: 10 }; } };
  const handleB = { id: "B", async getFile() { return { name: "bad.sl2", lastModified: 200, size: 20 }; } };
  let picked = handleA;
  let shouldFailUpload = false;
  let resolveUpload = null;
  global.window = { showOpenFilePicker: async () => [picked] };
  global.FormData = class {
    constructor() { this.map = new Map(); }
    append(k, v) { this.map.set(k, v); }
    get(k) { return this.map.get(k); }
  };
  global.fetch = async (url) => {
    if (url === "/api/meta") {
      return {
        ok: true,
        json: async () => ({
          has_local_save: false,
          is_static_pages: true,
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
          source: "Demo", is_demo: true, md5_ok: true, unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
          os_status: "demo", os_message: "", warnings: [],
        }),
      };
    }
    if (url === "/api/saves/upload") {
      if (shouldFailUpload) {
        return { ok: false, json: async () => ({ detail: "Invalid BND4 header." }) };
      }
      if (resolveUpload) {
        return new Promise((r) => { resolveUpload = () => r({
          ok: true,
          json: async () => ({
            source: "A.sl2", is_demo: false, md5_ok: true, unique_parts_count: 1,
            owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
            os_status: "demo", os_message: "", warnings: [],
          }),
        }); });
      }
      return {
        ok: true,
        json: async () => ({
          source: "A.sl2", is_demo: false, md5_ok: true, unique_parts_count: 1,
          owned: { legs: ["LG-011 MELANDER"], expansion: [] }, equipped: null,
          os_status: "demo", os_message: "", warnings: [],
        }),
      };
    }
    return { ok: true, json: async () => ({ builds: [], error: "stub" }) };
  };

  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");
  await app.init();

  // In-flight pick must NOT assign saveHandle before upload resolves
  resolveUpload = true;
  const pickPromise = elements.get("btnAutoLoad").onclick();
  await new Promise((r) => setImmediate(r));
  assert.equal(app.state.saveHandle, null);
  assert.equal(typeof resolveUpload, "function");
  resolveUpload();
  resolveUpload = null;
  await pickPromise;
  assert.equal(app.state.saveHandle, handleA);
  assert.equal(app.state.saveMtime, 100);
  assert.equal(app.state.saveSize, 10);

  // Picking a corrupted replacement file must preserve handleA and its metadata
  picked = handleB;
  shouldFailUpload = true;
  await elements.get("btnAutoLoad").onclick();
  assert.equal(app.state.saveHandle, handleA);
  assert.equal(app.state.saveMtime, 100);
  assert.equal(app.state.saveSize, 10);
});

test("renderMissionBrief shows hidden part progress, hides collected hints, and escapes HTML", () => {
  const { elements } = setupGlobals();
  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");
  const baseMission = {
    id: "ch2_infiltrate_grid_086",
    chapter: 2,
    code: "M12",
    name: "Infiltrate Grid 086",
    ng_cycle: "NG",
    length: "long",
    enemies: { summary: "MTs" },
    terrain: { summary: "Foundry" },
    tactical_summary: "Bring ammo",
    preferred_archetypes: [],
    hidden_parts: [
      { name: "HC-3000 WRECKER", kind: "Head", hint: "Drop down hole" },
      { name: "WB-0010 <XSS>", kind: "Chainsaw", hint: "<img onerror=1>" },
    ],
  };

  // Null saveData treats nothing as owned
  app.state.saveData = null;
  assert.equal(app.isPartOwned("HC-3000 WRECKER"), false);
  app.renderMissionBrief(baseMission);
  const card = elements.get("missionBriefCard");
  assert.match(card.innerHTML, /Hidden Parts: <strong>0\/2<\/strong> collected \(2 missing\)/);
  assert.match(card.innerHTML, /Drop down hole/);
  assert.ok(!card.innerHTML.includes("<XSS>"));
  assert.ok(!card.innerHTML.includes("<img"));

  // Partial ownership (including Unit in leftBack for Weapon Bay) hides collected hint
  app.state.saveData = { owned: { head: ["HC-3000 WRECKER"], leftBack: [] } };
  app.renderMissionBrief(baseMission);
  assert.match(card.innerHTML, /<strong>1\/2<\/strong> collected \(1 missing\)/);
  assert.ok(!card.innerHTML.includes("Drop down hole"));
  assert.match(card.innerHTML, /&lt;img onerror=1&gt;/);

  // Full ownership collapses to compact badge
  app.state.saveData = { owned: { head: ["HC-3000 WRECKER"], leftBack: ["WB-0010 <XSS>"] } };
  app.renderMissionBrief(baseMission);
  assert.match(card.innerHTML, /Hidden Parts: 2\/2/);
  assert.ok(!card.innerHTML.includes("missing"));

  // Mission without hidden parts omits the block
  app.renderMissionBrief({ ...baseMission, hidden_parts: [] });
  assert.ok(!card.innerHTML.includes("hidden-parts-block"));
});

test("renderResults shows current build score, delta vs #1, expansion, and breakdown strip", () => {
  const { elements } = setupGlobals();
  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");

  const mkBuild = (score) => ({
    rank: 1,
    score,
    archetype_label: "Melee Rush",
    build: { expansion: "ASSAULT ARMOR" },
    stats: { legType: "Bipedal", weightClass: "Midweight", totalWeight: 70000, effectiveAP: 14000, attitudeStability: 2000, boostSpeed: 350, accImpactPerSec: 400, directDps: 2000, enSupplyEfficiency: 6000 },
    reasons: [],
    analysis: { archetype_label: "Melee Rush", strengths: [], issues: [] },
  });

  const emptySlots = { rightArm: null, leftArm: null, rightBack: null, leftBack: null, head: null, core: null, arms: null, legs: null, booster: null, fcs: null, generator: null, expansion: null };

  // Case 1: valid baseline with score_breakdown and Top #1
  app.state.lastResults = {
    baseline: {
      score: 103.8,
      build: { ...emptySlots, expansion: "PULSE ARMOR" },
      stats: { legType: "Bipedal", weightClass: "Midweight", totalWeight: 72400, expansion: "PULSE ARMOR" },
      score_breakdown: {
        ap: 78.0, stability: 84.0, speed: 92.0, en: 88.0, stagger: 96.0, damage: 104.0,
        weights: { ap: 60, stability: 60, speed: 65, en: 70, stagger: 85, damage: 90 },
        weighted_raw: 97.3, adjustments: 6.5, empty_penalty: 0.0, required_bonus: 0.0, total: 103.8,
      },
      analysis: { archetype_label: "Melee Rush", strengths: [], issues: [] },
    },
    builds: [mkBuild(112.2)],
    analyzed_archetypes: ["melee_rush"],
  };
  app.renderResults();
  let html = elements.get("baselineAnalysis").innerHTML;
  assert.match(html, /Score 103\.8/);
  assert.match(html, /-8\.4 vs #1/);
  assert.match(html, /PULSE ARMOR/);
  for (const label of ["AP", "Stab", "Speed", "EN", "Stagger", "Dmg", "Adjustments"]) {
    assert.ok(html.includes(label), `missing ${label}`);
  }
  assert.match(html, /78\.0/);
  assert.match(html, /104\.0/);
  assert.match(html, /\+6\.5/);

  // Case 2: invalid baseline (score === null)
  app.state.lastResults = {
    baseline: {
      score: null,
      build: { ...emptySlots, expansion: "(NOTHING)" },
      stats: { legType: "Bipedal", weightClass: "Heavyweight", totalWeight: 90000, expansion: "(NOTHING)" },
      score_breakdown: null,
      analysis: { archetype_label: "Melee Rush", strengths: [], issues: [{ severity: "error", text: "Overburdened" }] },
    },
    builds: [mkBuild(112.2)],
    analyzed_archetypes: [],
  };
  app.renderResults();
  html = elements.get("baselineAnalysis").innerHTML;
  assert.match(html, /Invalid build/);
  assert.match(html, /\(NOTHING\)/);
  assert.ok(!html.includes("NaN"));
  assert.ok(!html.includes("score-breakdown"));

  // Case 3: valid baseline with empty builds list omits vs #1 delta
  app.state.lastResults = {
    baseline: {
      score: 95.0,
      build: { ...emptySlots, expansion: "ASSAULT ARMOR" },
      stats: { legType: "Bipedal", weightClass: "Midweight", totalWeight: 70000, expansion: "ASSAULT ARMOR" },
      score_breakdown: {
        ap: 90.0, stability: 90.0, speed: 90.0, en: 90.0, stagger: 90.0, damage: 90.0,
        weights: { ap: 60, stability: 60, speed: 65, en: 0, stagger: 85, damage: 90 },
        weighted_raw: 90.0, adjustments: 5.0, empty_penalty: -8.0, required_bonus: 8.0, total: 95.0,
      },
      analysis: { archetype_label: "Melee Rush", strengths: [], issues: [] },
    },
    builds: [],
    analyzed_archetypes: [],
  };
  app.renderResults();
  html = elements.get("baselineAnalysis").innerHTML;
  assert.match(html, /Score 95\.0/);
  assert.ok(!html.includes("vs #1"));
  assert.match(html, /EN \(off\)/);
  assert.match(html, /Empty slots/);
  assert.match(html, /Required weapon/);
});

test("renderMissionBrief shows S-Rank Budget block and handles bonus/zero-ammo edge cases", () => {
  const { elements } = setupGlobals();
  delete require.cache[require.resolve("../static/app.js")];
  const app = require("../static/app.js");
  const baseMission = {
    id: "ch1_attack_the_watchpoint",
    chapter: 1,
    code: "M11",
    name: "Attack the Watchpoint",
    ng_cycle: "NG",
    length: "medium",
    enemies: { summary: "MTs" },
    terrain: { summary: "Watchpoint" },
    tactical_summary: "Break Balteus shield",
    preferred_archetypes: [],
    hidden_parts: [],
  };

  app.renderMissionBrief({ ...baseMission, s_rank_threshold: 6748, max_clear_time: 1400, bullet_cost_rate: 1.0 });
  let html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /srank-budget-block/);
  assert.match(html, /6,748/);
  assert.match(html, /23:20/);
  assert.match(html, /Repair Kits do not penalize rank/);

  app.renderMissionBrief({ ...baseMission, s_rank_threshold: -349939, max_clear_time: 864, bullet_cost_rate: 0.0 });
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /bonus-offset/);
  assert.match(html, /14:24/);
  assert.match(html, /0&times;/);

  app.renderMissionBrief(baseMission);
  html = elements.get("missionBriefCard").innerHTML;
  assert.ok(!html.includes("srank-budget-block"));

  // Log chips & safe YouTube walkthrough link (rejects unsafe URLs)
  app.renderMissionBrief({
    ...baseMission,
    has_combat_logs: true,
    has_data_logs: true,
    walkthrough_url: "https://www.youtube.com/watch?v=-bp3b1bOXQo",
  });
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /Combat Logs/);
  assert.match(html, /Data Logs/);
  assert.match(html, /https:\/\/www\.youtube\.com\/watch\?v=-bp3b1bOXQo/);

  app.renderMissionBrief({ ...baseMission, walkthrough_url: "javascript:alert(1)" });
  html = elements.get("missionBriefCard").innerHTML;
  assert.ok(!html.includes("javascript:"));
  assert.ok(!html.includes("guide-link"));

  // Mission rank badge from MissionAchieve
  app.state.missionProgress = { mission_ranks: { [baseMission.id]: "S" } };
  app.renderMissionBrief(baseMission);
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /class="mission-chip rank-s">Rank: S<\/span>/);

  app.state.missionProgress = { mission_ranks: { [baseMission.id]: "A" } };
  app.renderMissionBrief(baseMission);
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /class="mission-chip rank-other">Rank: A<\/span>/);

  app.state.missionProgress = { mission_ranks: {} };
  app.renderMissionBrief(baseMission);
  html = elements.get("missionBriefCard").innerHTML;
  assert.ok(!html.includes("Rank:"));

  // Hidden Parts timestamp deep-link & Arena walkthrough link
  app.state.saveData = null;
  app.renderMissionBrief({
    ...baseMission,
    walkthrough_url: "https://www.youtube.com/watch?v=Ln4o4JNzxoQ",
    hidden_parts: [{ name: "HC-3000 WRECKER", kind: "Head", hint: "Drop down", video_sec: 138 }],
  });
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /Ln4o4JNzxoQ&amp;t=138s/);
  assert.match(html, /2:18/);

  app.renderArenaBrief({
    id: "arena_126",
    rank_label: "03/S",
    pilot_name: "King",
    ac_name: "ASTER CROWN",
    category: "records",
    enemy_stats: { ap: 12950, boostSpeed: 310, weakestDefense: "Explosive" },
    enemy_loadout: {},
    preferred_archetypes: [],
    walkthrough_url: "https://www.youtube.com/watch?v=IyTbRXGShVU&t=4s",
  });
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /IyTbRXGShVU&amp;t=4s/);
  assert.match(html, /S-Rank Guide/);

  // Fractional max_clear_time rounds total seconds (119.6 -> 2:00, not 1:60)
  app.renderMissionBrief({ ...baseMission, s_rank_threshold: 5000, max_clear_time: 119.6 });
  html = elements.get("missionBriefCard").innerHTML;
  assert.match(html, /2:00/);
  assert.ok(!html.includes("1:60"));
});

test("runOptimize only refreshes active upgrades tab when upgradesDirty is true", async () => {
  const { elements } = setupGlobals();
  const calls = [];
  global.fetch = async (url) => {
    calls.push(url);
    return { ok: true, json: async () => (url === "/api/upgrades" ? { single_upgrades: [], combo_upgrades: [], note: "" } : { builds: [] }) };
  };
  const app = require("../static/app.js");
  app.state.saveData = { owned: {} };
  global.document.getElementById("tab-upgrades").classList.contains = (cls) => cls === "active";

  app.state.upgradesDirty = false;
  await app.runOptimize();
  assert.deepEqual(calls, ["/api/optimize"]);

  calls.length = 0;
  app.state.upgradesDirty = true;
  await app.runOptimize();
  assert.deepEqual(calls, ["/api/optimize", "/api/upgrades"]);
});

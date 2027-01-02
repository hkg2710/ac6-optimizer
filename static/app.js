"use strict";

const SLOT_LABELS = {
  rightArm: "R-Arm",
  leftArm: "L-Arm",
  rightBack: "R-Back",
  leftBack: "L-Back",
  head: "Head",
  core: "Core",
  arms: "Arms",
  legs: "Legs",
  booster: "Booster",
  fcs: "FCS",
  generator: "Generator",
  expansion: "Expansion",
};
const ALL_SLOTS = Object.keys(SLOT_LABELS);

const WEIGHT_LABELS = {
  ap: "AP / Bulk",
  speed: "Speed / QB",
  stagger: "Stagger",
  damage: "Damage",
  en: "EN / Regen",
  stability: "Stability",
};

const MISSION_LENGTH_LABELS = {
  short: "Short Mission",
  medium: "Medium Mission",
  long: "Long Mission (conserve ammo/AP)",
};

const ARCHETYPE_LABELS = {
  melee_rush: "Close-Range Stagger & Melee",
  mid_kinetic: "Dual-Gun Mid-Range",
  energy_spec: "Energy Specialist (VE-20)",
  tetra_artillery: "Tetrapod Hover Heavy Artillery",
  tank_juggernaut: "Tank Juggernaut",
  missile_kite: "Mobile Missile / AoE",
  pulse_breaker: "Pulse Shield Breaker",
};

const OS_LABELS = {
  kinetic: { label: "Kinetic (+3%/lvl)", max: 5 },
  explosive: { label: "Explosive (+3%/lvl)", max: 5 },
  energy: { label: "Energy (+3%/lvl)", max: 5 },
  melee: { label: "Melee (+5%/lvl)", max: 3 },
  direct_hit: { label: "Direct Hit (+5%/lvl)", max: 3 },
  mitigation: { label: "ACS Mitigation (+3%)", max: 5 },
};

const STAT_ROWS = [
  ["ap", "AP", true, 0],
  ["effectiveAP", "Effective AP (avg)", true, 0],
  ["defKinetic", "Anti-Kinetic Defense", true, 0],
  ["defEnergy", "Anti-Energy Defense", true, 0],
  ["defExplosive", "Anti-Explosive Defense", true, 0],
  ["attitudeStability", "Attitude Stability", true, 0],
  ["attitudeRecovery", "Attitude Recovery", true, 1],
  ["shieldMitigation", "Shield Mitigation", true, 1],
  ["boostSpeed", "Boost Speed", true, 1],
  ["hoverSpeed", "Tetrapod Hover Speed", true, 1],
  ["qbSpeed", "QB Speed", true, 1],
  ["qbJetDuration", "QB Jet Duration (s)", true, 2],
  ["qbReloadTime", "QB Reload Time (s)", false, 2],
  ["qbENConsumption", "QB EN Consumption", false, 0],
  ["maxConsecQB", "Max Consecutive QB", true, 0],
  ["abSpeed", "Assault Boost Speed", true, 1],
  ["abENConsumption", "AB EN Consumption / s", false, 0],
  ["maxABDuration", "Max Assault Boost (s)", true, 1],
  ["upwardSpeed", "Upward Speed", true, 1],
  ["upwardENConsumption", "Upward EN / s", false, 0],
  ["meleeBoost", "Melee Thrust Speed", true, 1],
  ["meleeAtkENConsump", "Melee Attack EN", false, 0],
  ["jumpHeight", "Jump Height", true, 0],
  ["jumpDistance", "Jump Distance", true, 0],
  ["enCapacity", "EN Capacity", true, 0],
  ["enOutput", "EN Output", true, 0],
  ["enSupplyEfficiency", "EN Supply Efficiency", true, 0],
  ["enChargeSupplyEff", "EN Supply Eff (1 Charge)", true, 0],
  ["enRechargeDelay", "EN Recharge Delay (s)", false, 2],
  ["enRedlineDelay", "EN Redline Delay (s)", false, 2],
  ["postRecoveryENSupply", "Post-Recovery EN Supply", true, 0],
  ["fullRechargeTime", "Full Recharge Time (s)", false, 2],
  ["enFirearmSpec", "EN Firearm Spec", true, 0],
  ["armsMeleeSpec", "Arms Melee Spec", true, 0],
  ["armsFirearmSpec", "Arms Firearm Spec", true, 0],
  ["armsRecoilControl", "Arms Recoil Control", true, 0],
  ["recoilLoad", "Sustained Recoil Load", false, 1],
  ["dps", "Sustained DPS", true, 1],
  ["directDps", "Direct Hit DPS", true, 1],
  ["impactPerSec", "Impact / s", true, 1],
  ["accImpactPerSec", "Acc. Impact / s (Stagger)", true, 1],
  ["targetTracking", "Target Tracking", true, 1],
  ["fcsAvg", "FCS Avg Assist", true, 1],
  ["scanDistance", "Scan Distance (m)", true, 0],
  ["scanEffectDuration", "Scan Duration (s)", true, 1],
  ["totalAmmoCost", "Max Reserve Ammo Cost", false, 0],
];

const state = {
  meta: null,
  legMeta: new Map(),
  unitMeleeDesc: new Map(),
  saveData: null,
  savePath: null,
  saveHandle: null,
  saveMtime: null,
  saveSize: null,
  missionId: null,
  useMissionPreset: true,
  missionSelectionMode: "auto",
  missionProgress: null,
  targetMode: "campaign",
  arenaId: null,
  arenaSelectionMode: "auto",
  arenaProgress: null,
  preset: "pve_auto",
  archetype: "",
  swapStyle: "balanced",
  customWeightsModified: false,
  weights: {},
  legTypes: new Set(),
  locked: {},
  excluded: new Set(),
  osTuning: {
    kinetic: 0,
    explosive: 0,
    energy: 0,
    melee: 0,
    direct_hit: 0,
    mitigation: 0,
    weapon_bay: false,
    expansions: [],
  },
  lastResults: null,
  selectedRank: 0,
  compareTarget: "baseline",
  upgradesDirty: true,
  optSeq: 0,
  upgradeSeq: 0,
  saveSeq: 0,
};

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 3200) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), ms);
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function fmtWeapon(name) {
  const desc = state.unitMeleeDesc.get(name);
  return desc ? `${escapeHtml(name)} [${escapeHtml(desc)}]` : escapeHtml(name);
}

function fmt(val, dec = 0) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
}

function fmtDeltaCell(diff, dec = 0, higherBetter = true) {
  if (diff === null || diff === undefined || Number.isNaN(diff)) return `<td class="num">—</td>`;
  if (Math.abs(diff) < (dec === 0 ? 0.5 : 0.01)) return `<td class="num">0</td>`;
  const isGood = higherBetter ? diff > 0 : diff < 0;
  const sign = diff > 0 ? "+" : "";
  return `<td class="num ${isGood ? "good" : "bad"}">${sign}${fmt(diff, dec)}</td>`;
}

async function fetchJson(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP error ${res.status}`);
  return data;
}

const SWAP_STYLE_STORAGE_KEY = "ac6_swap_style";
const VALID_SWAP_STYLES = new Set(["no_swap", "casual", "balanced", "pro"]);

function loadSwapStyleFromStorage() {
  try {
    const raw = localStorage.getItem(SWAP_STYLE_STORAGE_KEY);
    if (raw && VALID_SWAP_STYLES.has(raw)) {
      state.swapStyle = raw;
    }
  } catch {
    // Ignore storage errors
  }
  return state.swapStyle;
}

function saveSwapStyleToStorage() {
  try {
    localStorage.setItem(SWAP_STYLE_STORAGE_KEY, state.swapStyle);
  } catch {
    // Ignore storage errors
  }
}

function markUpgradesDirty() {
  state.upgradesDirty = true;
  state.upgradeSeq++;
}

function saveOsToStorage() {
  // Never overwrite saved manual OS defaults while viewing a save-derived OS state
  if (state.saveData && (state.saveData.os_status === "empty" || state.saveData.os_status === "parsed")) return;
  try {
    localStorage.setItem("ac6_opt_os", JSON.stringify(state.osTuning));
  } catch {}
}

function loadOsFromStorage() {
  for (const k of Object.keys(OS_LABELS)) state.osTuning[k] = 0;
  state.osTuning.weapon_bay = false;
  state.osTuning.expansions = [];
  try {
    const raw = localStorage.getItem("ac6_opt_os");
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return;
    for (const [k, cfg] of Object.entries(OS_LABELS)) {
      const v = parsed[k];
      if (typeof v === "number" && Number.isFinite(v)) {
        state.osTuning[k] = Math.max(0, Math.min(cfg.max, Math.round(v)));
      }
    }
    if (typeof parsed.weapon_bay === "boolean") {
      state.osTuning.weapon_bay = parsed.weapon_bay;
    }
    if (Array.isArray(parsed.expansions)) {
      state.osTuning.expansions = parsed.expansions.filter((n) => typeof n === "string");
    }
  } catch {}
}

function updatePartCountUi() {
  if (!state.saveData) return;
  const count = state.saveData.unique_parts_count || 0;
  const badge = $("invCountBadge");
  if (badge) badge.textContent = String(count);
  const pill = $("saveStatus");
  if (!pill) return;
  if (state.saveData.is_demo) {
    pill.textContent = `${state.saveData.source} • ${count} parts`;
    pill.className = "status-pill warn";
  } else {
    const okTxt = state.saveData.md5_ok ? "MD5 OK" : "MD5 warning";
    pill.textContent = `Save loaded (${count} parts • ${okTxt})`;
    pill.className = "status-pill " + (state.saveData.md5_ok ? "ok" : "warn");
  }
}

function syncManualExpansions() {
  if (!state.saveData || state.saveData.is_demo) return;
  const validExp = new Set((state.meta.catalog.Expansion || []).map((p) => p.name));
  const picked = (state.osTuning.expansions || []).filter((n) => validExp.has(n));
  state.saveData.owned.expansion = picked;
  if (state.saveData.owned_counts) state.saveData.owned_counts.expansion = picked.length;
  const uniq = new Set();
  for (const list of Object.values(state.saveData.owned)) {
    for (const n of list || []) uniq.add(n);
  }
  state.saveData.unique_parts_count = uniq.size;
  updatePartCountUi();
}

function getMissionMeta(missionId) {
  if (!missionId || !state.meta || !Array.isArray(state.meta.missions)) return null;
  return state.meta.missions.find((m) => m.id === missionId) || null;
}

function getArenaMeta(arenaId) {
  if (!arenaId || !state.meta || !Array.isArray(state.meta.arena)) return null;
  return state.meta.arena.find((a) => a.id === arenaId) || null;
}

function renderArenaDropdown() {
  const sel = $("missionSelect");
  if (!sel || !state.meta) return;
  sel.innerHTML = `<option value="">— Free Mode (No Opponent) —</option>`;
  const clearedSet = new Set((state.arenaProgress && Array.isArray(state.arenaProgress.cleared_arena_ids)) ? state.arenaProgress.cleared_arena_ids : []);
  const groups = [
    { key: "records", label: "Records (29/F → 01/S)" },
    { key: "analysis", label: "Analysis (NG+ / NG++)" },
  ];
  for (const g of groups) {
    const grp = document.createElement("optgroup");
    grp.label = g.label;
    const items = (state.meta.arena || []).filter((a) => a.category === g.key);
    for (const a of items) {
      const opt = document.createElement("option");
      opt.value = a.id;
      const mark = clearedSet.has(a.id) ? " ✓" : "";
      opt.textContent = `${a.rank_label}: ${a.pilot_name} — ${a.ac_name}${mark}`;
      grp.appendChild(opt);
    }
    sel.appendChild(grp);
  }
  sel.value = state.arenaId || "";
}

function renderArenaStatus() {
  const badge = $("missionStatusBadge");
  const noteEl = $("missionNote");
  const candWrap = $("missionCandidates");
  const btnSave = $("btnUseSaveMission");
  if (!badge || !noteEl || !candWrap || !btnSave) return;

  const ap = state.arenaProgress;
  const recId = ap && ap.recommended_arena_id;
  if (!state.arenaId) {
    badge.textContent = "Free Mode";
    badge.className = "mission-badge";
    noteEl.textContent = "Using free preset and custom weights (not tied to an Arena match).";
  } else {
    if (state.useMissionPreset && state.customWeightsModified) {
      badge.textContent = "Arena profile + custom weights";
      badge.className = "mission-badge manual";
    } else if (!state.useMissionPreset) {
      badge.textContent = "Arena + Custom Preset";
      badge.className = "mission-badge manual";
    } else if (state.arenaSelectionMode === "auto" && ap && ap.detection_mode === "save_flags") {
      badge.textContent = `Records ${ap.records_cleared}/${ap.records_total} • Analysis ${ap.analysis_cleared}/${ap.analysis_total}`;
      badge.className = "mission-badge high";
    } else {
      badge.textContent = state.arenaSelectionMode === "auto" ? "Next Arena Duel" : "Manual Selection";
      badge.className = "mission-badge " + (state.arenaSelectionMode === "auto" ? "inferred" : "manual");
    }
    noteEl.textContent = (ap && ap.note) || "Select an Arena opponent for 1v1 counter optimization.";
  }

  if (state.arenaSelectionMode === "manual" && recId && recId !== state.arenaId) {
    btnSave.classList.remove("hidden");
  } else {
    btnSave.classList.add("hidden");
  }

  const candIds = (ap && Array.isArray(ap.candidate_arena_ids)) ? ap.candidate_arena_ids : [];
  if (candIds.length >= 2) {
    candWrap.innerHTML = "";
    for (const cid of candIds) {
      const a = getArenaMeta(cid);
      if (!a) continue;
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "candidate-pill" + (state.arenaId === cid ? " active" : "");
      pill.textContent = `${a.rank_label}: ${a.ac_name}`;
      pill.onclick = () => selectArena(cid, { mode: "manual", triggerOptimize: true });
      candWrap.appendChild(pill);
    }
    candWrap.classList.remove("hidden");
  } else {
    candWrap.classList.add("hidden");
    candWrap.innerHTML = "";
  }
}

function selectArena(arenaId, { mode = "manual", triggerOptimize = true } = {}) {
  const a = getArenaMeta(arenaId);
  state.arenaId = a ? a.id : null;
  state.arenaSelectionMode = mode;
  state.useMissionPreset = true;
  state.customWeightsModified = false;
  if (a) {
    state.preset = a.preset_base;
    state.weights = { ...a.weights };
  } else {
    const p = (state.meta.presets || []).find((x) => x.id === state.preset) || state.meta.presets[0];
    if (p) {
      state.preset = p.id;
      state.weights = { ...p.weights };
    }
  }
  const sel = $("missionSelect");
  if (sel && state.targetMode === "arena") sel.value = state.arenaId || "";
  renderPresets();
  renderSliders();
  renderArenaStatus();
  markUpgradesDirty();
  if (triggerOptimize) runOptimize();
}

function switchTargetMode(mode, { triggerOptimize = true } = {}) {
  const next = mode === "arena" ? "arena" : "campaign";
  state.targetMode = next;
  const titleEl = $("targetPanelTitle");
  if (titleEl) titleEl.textContent = next === "arena" ? "Arena Opponent" : "Mission";
  const bCamp = $("btnModeCampaign");
  const bArena = $("btnModeArena");
  if (bCamp) {
    if (next === "campaign") bCamp.classList.add("active");
    else bCamp.classList.remove("active");
    if (typeof bCamp.setAttribute === "function") bCamp.setAttribute("aria-selected", String(next === "campaign"));
  }
  if (bArena) {
    if (next === "arena") bArena.classList.add("active");
    else bArena.classList.remove("active");
    if (typeof bArena.setAttribute === "function") bArena.setAttribute("aria-selected", String(next === "arena"));
  }
  state.useMissionPreset = true;
  state.customWeightsModified = false;
  state.archetype = "";
  const archSel = $("archetypeSelect");
  if (archSel) archSel.value = "";
  const briefCard = $("missionBriefCard");
  if (briefCard) {
    briefCard.classList.add("hidden");
    briefCard.innerHTML = "";
  }
  markUpgradesDirty();

  if (next === "arena") {
    if (!state.arenaId && state.arenaProgress && getArenaMeta(state.arenaProgress.recommended_arena_id)) {
      state.arenaId = state.arenaProgress.recommended_arena_id;
    }
    const a = getArenaMeta(state.arenaId);
    if (a) {
      state.preset = a.preset_base;
      state.weights = { ...a.weights };
    } else {
      const p = (state.meta.presets || []).find((x) => x.id === state.preset) || state.meta.presets[0];
      if (p) {
        state.preset = p.id;
        state.weights = { ...p.weights };
      }
    }
    renderArenaDropdown();
    renderArenaStatus();
  } else {
    const m = getMissionMeta(state.missionId);
    if (m) {
      state.preset = m.preset_base;
      state.weights = { ...m.weights };
    } else {
      const p = (state.meta.presets || []).find((x) => x.id === state.preset) || state.meta.presets[0];
      if (p) {
        state.preset = p.id;
        state.weights = { ...p.weights };
      }
    }
    renderMissionDropdown();
    renderMissionStatus();
  }
  renderPresets();
  renderSliders();
  if (triggerOptimize) runOptimize();
}

function getMissionRank(missionId) {
  const ranks = state.missionProgress && state.missionProgress.mission_ranks;
  return (missionId && ranks && ranks[missionId]) || "";
}

function renderMissionDropdown() {
  const sel = $("missionSelect");
  if (!sel || !state.meta) return;
  sel.innerHTML = `<option value="">— Free Mode (No Mission) —</option>`;
  const chapters = state.meta.chapters || [1, 2, 3, 4, 5];
  for (const ch of chapters) {
    const grp = document.createElement("optgroup");
    grp.label = `Chapter ${ch}`;
    const items = (state.meta.missions || []).filter((m) => m.chapter === ch);
    for (const m of items) {
      const opt = document.createElement("option");
      opt.value = m.id;
      const cycleTag = m.ng_cycle && m.ng_cycle !== "NG" ? ` [${m.ng_cycle}]` : "";
      const rank = getMissionRank(m.id);
      const rankTag = rank ? ` [${rank}]` : "";
      opt.textContent = `${m.code}: ${m.name}${cycleTag}${rankTag}`;
      grp.appendChild(opt);
    }
    sel.appendChild(grp);
  }
  sel.value = state.missionId || "";
}

function renderMissionStatus() {
  const badge = $("missionStatusBadge");
  const noteEl = $("missionNote");
  const candWrap = $("missionCandidates");
  const btnSave = $("btnUseSaveMission");
  if (!badge || !noteEl || !candWrap || !btnSave) return;

  const mp = state.missionProgress;
  const recId = mp && mp.recommended_mission_id;

  if (!state.missionId) {
    badge.textContent = "Free Mode";
    badge.className = "mission-badge";
    noteEl.textContent = "Using free preset and custom weights (not tied to a mission).";
  } else {
    if (state.missionSelectionMode === "auto" && mp) {
      if (mp.confidence === "high") {
        badge.textContent = "Detected from Save";
        badge.className = "mission-badge high";
      } else {
        badge.textContent = "Estimated from Inventory";
        badge.className = "mission-badge inferred";
      }
    } else {
      if (!state.useMissionPreset) {
        badge.textContent = "Manual + Custom Preset";
      } else if (state.customWeightsModified) {
        badge.textContent = "Mission profile + custom weights";
      } else {
        badge.textContent = "Manual Selection";
      }
      badge.className = "mission-badge manual";
    }
    if (state.useMissionPreset && state.customWeightsModified && state.missionSelectionMode === "auto") {
      badge.textContent = "Mission profile + custom weights";
      badge.className = "mission-badge manual";
    }
    noteEl.textContent = (mp && mp.note) || "Select a mission for tailored build recommendations.";
  }
  if (mp && mp.detection_mode === "save_flags" && Array.isArray(mp.s_ranked_mission_ids)) {
    const totalMissions = (state.meta && Array.isArray(state.meta.missions) && state.meta.missions.length) || 59;
    noteEl.textContent += ` • S-Ranks: ${mp.s_ranked_mission_ids.length}/${totalMissions}`;
  }

  if (state.missionSelectionMode === "manual" && recId && recId !== state.missionId) {
    btnSave.classList.remove("hidden");
  } else {
    btnSave.classList.add("hidden");
  }

  const candIds = (mp && Array.isArray(mp.candidate_mission_ids)) ? mp.candidate_mission_ids : [];
  if (candIds.length >= 2) {
    candWrap.innerHTML = "";
    for (const cid of candIds) {
      const m = getMissionMeta(cid);
      if (!m) continue;
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "candidate-pill" + (state.missionId === cid ? " active" : "");
      const cycleTag = m.ng_cycle && m.ng_cycle !== "NG" ? ` [${m.ng_cycle}]` : "";
      pill.textContent = `${m.code}: ${m.name}${cycleTag}`;
      pill.onclick = () => selectMission(cid, { mode: "manual", triggerOptimize: true });
      candWrap.appendChild(pill);
    }
    candWrap.classList.remove("hidden");
  } else {
    candWrap.classList.add("hidden");
    candWrap.innerHTML = "";
  }
}

function selectMission(missionId, { mode = "manual", triggerOptimize = true } = {}) {
  const m = getMissionMeta(missionId);
  state.missionId = m ? m.id : null;
  state.missionSelectionMode = mode;
  state.useMissionPreset = true;
  state.customWeightsModified = false;
  if (m) {
    state.preset = m.preset_base;
    state.weights = { ...m.weights };
  } else {
    const p = (state.meta.presets || []).find((x) => x.id === state.preset) || state.meta.presets[0];
    if (p) {
      state.preset = p.id;
      state.weights = { ...p.weights };
    }
  }
  const sel = $("missionSelect");
  if (sel) sel.value = state.missionId || "";
  renderPresets();
  renderSliders();
  renderMissionStatus();
  markUpgradesDirty();
  if (triggerOptimize) runOptimize();
}

function renderPresets() {
  const grid = $("presetGrid");
  grid.innerHTML = "";
  for (const p of state.meta.presets) {
    const btn = document.createElement("button");
    btn.className = "preset-card" + (p.id === state.preset ? " active" : "");
    btn.textContent = p.label;
    btn.onclick = () => {
      state.preset = p.id;
      state.weights = { ...p.weights };
      state.customWeightsModified = false;
      const hasTarget = state.targetMode === "arena" ? Boolean(state.arenaId) : Boolean(state.missionId);
      if (hasTarget) {
        state.useMissionPreset = false;
        if (state.targetMode === "arena") {
          state.arenaSelectionMode = "manual";
          renderArenaStatus();
        } else {
          state.missionSelectionMode = "manual";
          renderMissionStatus();
        }
      }
      renderPresets();
      renderSliders();
      markUpgradesDirty();
      runOptimize();
    };
    grid.appendChild(btn);
  }
  const active = state.meta.presets.find((p) => p.id === state.preset);
  $("presetDesc").textContent = active ? active.description : "";
}

function renderSliders() {
  const wrap = $("weightSliders");
  wrap.innerHTML = "";
  for (const [k, label] of Object.entries(WEIGHT_LABELS)) {
    const row = document.createElement("div");
    row.className = "slider-row";
    const val = Math.round(state.weights[k] ?? 50);
    row.innerHTML = `
      <span>${label}</span>
      <input type="range" min="0" max="100" step="5" value="${val}" data-w="${k}" />
      <span>${val}</span>
    `;
    const input = row.querySelector("input");
    const num = row.querySelector("span:last-child");
    input.oninput = () => {
      state.weights[k] = Number(input.value);
      num.textContent = input.value;
      const hasTarget = state.targetMode === "arena" ? Boolean(state.arenaId) : Boolean(state.missionId);
      if (hasTarget && state.useMissionPreset && !state.customWeightsModified) {
        state.customWeightsModified = true;
        if (state.targetMode === "arena") renderArenaStatus();
        else renderMissionStatus();
      }
      markUpgradesDirty();
    };
    wrap.appendChild(row);
  }
}

function renderLegTypes() {
  const wrap = $("legTypePills");
  wrap.innerHTML = "";
  for (const lt of state.meta.leg_types) {
    const pill = document.createElement("button");
    pill.className = "pill" + (state.legTypes.has(lt) ? " active" : "");
    pill.textContent = lt;
    pill.onclick = () => {
      if (state.legTypes.has(lt)) {
        if (state.legTypes.size === 1) return; // keep at least one
        state.legTypes.delete(lt);
        if (lt === "Tank" && state.locked.booster === "(NOTHING)") {
          delete state.locked.booster;
          renderLockSelectors();
          showToast("Cleared booster lock '(NOTHING)' (Tank legs disabled).");
        }
        if (state.locked.legs) {
          if (!state.legTypes.has(state.legMeta.get(state.locked.legs))) {
            const dropped = state.locked.legs;
            delete state.locked.legs;
            renderLockSelectors();
            showToast(`Unlocked legs ${dropped} (outside selected leg types).`);
          }
        }
      } else {
        state.legTypes.add(lt);
      }
      renderLegTypes();
      markUpgradesDirty();
    };
    wrap.appendChild(pill);
  }
}

function renderOsControls() {
  const wrap = $("osControls");
  wrap.innerHTML = "";
  for (const [k, cfg] of Object.entries(OS_LABELS)) {
    const row = document.createElement("div");
    row.className = "slider-row";
    const rawVal = Number(state.osTuning[k] ?? 0);
    const val = Math.max(0, Math.min(cfg.max, Number.isFinite(rawVal) ? Math.round(rawVal) : 0));
    state.osTuning[k] = val;
    row.innerHTML = `
      <span>${cfg.label}</span>
      <input type="range" min="0" max="${cfg.max}" step="1" value="${val}" />
      <span>Lv.${val}</span>
    `;
    const input = row.querySelector("input");
    const num = row.querySelector("span:last-child");
    input.oninput = () => {
      state.osTuning[k] = Number(input.value);
      num.textContent = `Lv.${input.value}`;
      saveOsToStorage();
      markUpgradesDirty();
    };
    wrap.appendChild(row);
  }
  const wb = $("osWeaponBay");
  wb.checked = Boolean(state.osTuning.weapon_bay);
  wb.onchange = () => {
    state.osTuning.weapon_bay = wb.checked;
    saveOsToStorage();
    pruneInvalidLocks();
    renderLockSelectors();
    markUpgradesDirty();
  };

  const expWrap = $("osExpansions");
  expWrap.innerHTML = "";
  const isDemo = Boolean(state.saveData && state.saveData.is_demo);
  const activeExp = new Set(
    isDemo ? (state.saveData.owned.expansion || []) : (state.osTuning.expansions || [])
  );
  for (const item of (state.meta.catalog.Expansion || [])) {
    const lbl = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = item.name;
    cb.checked = activeExp.has(item.name);
    cb.disabled = isDemo;
    cb.onchange = () => {
      const checked = Array.from(expWrap.querySelectorAll("input:checked")).map((el) => el.value);
      state.osTuning.expansions = checked;
      saveOsToStorage();
      syncManualExpansions();
      pruneInvalidLocks();
      renderLockSelectors();
      renderInventory();
      markUpgradesDirty();
    };
    const txt = document.createElement("span");
    txt.textContent = item.name;
    lbl.append(cb, txt);
    expWrap.appendChild(lbl);
  }
}

function pruneInvalidLocks() {
  const dropped = [];
  for (const [slot, val] of Object.entries({ ...state.locked })) {
    if (!getSlotOptions(slot).includes(val)) {
      delete state.locked[slot];
      dropped.push(slot);
    }
  }
  return dropped;
}

function getSlotOptions(slot) {
  if (!state.saveData) return [];
  const owned = new Set(state.saveData.owned[slot] || []);
  if (state.osTuning.weapon_bay && state.swapStyle !== "no_swap") {
    if (slot === "rightBack") (state.saveData.owned.rightArm || []).forEach((n) => owned.add(n));
    if (slot === "leftBack") (state.saveData.owned.leftArm || []).forEach((n) => owned.add(n));
  }
  const list = Array.from(owned).sort();
  if (["rightArm", "leftArm", "rightBack", "leftBack", "expansion"].includes(slot)) {
    list.push("(NOTHING)");
  } else if (slot === "booster") {
    const hasTank = state.legTypes.has("Tank") && (state.saveData.owned.legs || []).some((n) => state.legMeta.get(n) === "Tank");
    if (hasTank) list.push("(NOTHING)");
  }
  return list;
}

function applySlotLock(slot, value) {
  if (!value) {
    delete state.locked[slot];
    markUpgradesDirty();
    return { ok: true, message: null };
  }
  state.locked[slot] = value;
  if (state.excluded.delete(value)) renderExcludeTags();
  let message = null;
  if (slot === "legs") {
    const lt = state.legMeta.get(value);
    if (lt && !state.legTypes.has(lt)) {
      state.legTypes.add(lt);
      renderLegTypes();
      message = `Enabled ${lt} leg filter to match locked ${value}.`;
    }
    if (lt === "Tank" && state.locked.booster && state.locked.booster !== "(NOTHING)") {
      delete state.locked.booster;
      message = "Tank legs do not use a separate Booster — Booster lock cleared.";
    } else if (lt && lt !== "Tank" && state.locked.booster === "(NOTHING)") {
      delete state.locked.booster;
      message = "Non-Tank legs require a Booster — cleared (NOTHING) lock.";
    }
  } else if (slot === "booster" && state.locked.legs) {
    const lt = state.legMeta.get(state.locked.legs);
    if (value === "(NOTHING)" && lt !== "Tank") {
      delete state.locked.legs;
      message = "Booster = (NOTHING) is only valid on Tank legs — cleared legs lock.";
    } else if (value !== "(NOTHING)" && lt === "Tank") {
      delete state.locked.legs;
      message = "Separate Boosters cannot be used with Tank legs — cleared legs lock.";
    }
  }
  renderLockSelectors();
  markUpgradesDirty();
  return { ok: true, message };
}

function renderLockSelectors() {
  const grid = $("lockGrid");
  grid.innerHTML = "";
  for (const slot of ALL_SLOTS) {
    const row = document.createElement("div");
    row.className = "lock-row";
    const opts = getSlotOptions(slot);
    const curLock = state.locked[slot] || "";
    const sel = document.createElement("select");
    sel.className = curLock ? "locked" : "";
    sel.innerHTML = `<option value="">(Auto)</option>` + opts.map(
      (n) => `<option value="${escapeHtml(n)}"${n === curLock ? " selected" : ""}>${escapeHtml(n)}</option>`
    ).join("");
    sel.onchange = () => {
      const { message } = applySlotLock(slot, sel.value);
      if (message) showToast(message);
    };
    const lbl = document.createElement("label");
    lbl.textContent = SLOT_LABELS[slot];
    row.append(lbl, sel);
    grid.appendChild(row);
  }
}

function excludePart(name) {
  state.excluded.add(name);
  let removedLock = false;
  for (const [slot, val] of Object.entries({ ...state.locked })) {
    if (val === name) {
      delete state.locked[slot];
      removedLock = true;
    }
  }
  if (removedLock) renderLockSelectors();
  renderExcludeTags();
  markUpgradesDirty();
  return removedLock;
}

function renderExcludeTags() {
  const list = $("excludeTags");
  list.innerHTML = "";
  if (state.excluded.size === 0) {
    list.innerHTML = `<span class="hint-text">No excluded parts.</span>`;
    return;
  }
  for (const name of Array.from(state.excluded).sort()) {
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.innerHTML = `${escapeHtml(name)} <button title="Remove">×</button>`;
    tag.querySelector("button").onclick = () => {
      state.excluded.delete(name);
      renderExcludeTags();
      markUpgradesDirty();
    };
    list.appendChild(tag);
  }
}

function populateAllPartsDatalist() {
  const dl = $("allPartsList");
  const names = new Set();
  for (const items of Object.values(state.meta.catalog)) {
    for (const p of items) names.add(p.name);
  }
  dl.innerHTML = Array.from(names).sort().map((n) => `<option value="${escapeHtml(n)}"></option>`).join("");
}

function applySaveData(data, { isAutoWatch = false } = {}) {
  state.saveData = data;
  state.savePath = data.is_demo ? null : (data.source && data.source.endsWith(".sl2") && data.mtime ? data.source : null);
  state.saveMtime = data.mtime || null;
  state.saveSize = data.size || null;
  markUpgradesDirty();

  // Reset leg filter if the newly loaded inventory has no matching legs
  const ownedLegs = data.owned.legs || [];
  if (ownedLegs.length && !ownedLegs.some((n) => state.legTypes.has(state.legMeta.get(n)))) {
    state.legTypes = new Set(state.meta.leg_types);
    renderLegTypes();
  }

  updatePartCountUi();
  $("osMessage").textContent = data.os_message || "";
  if (data.os_status === "empty") {
    // Reset in-memory view only so peeking at a fresh save does not wipe stored endgame OS settings
    for (const k of Object.keys(OS_LABELS)) state.osTuning[k] = 0;
    state.osTuning.weapon_bay = false;
    state.osTuning.expansions = [];
  } else if (data.os_status === "parsed" && data.os_tuning) {
    // Apply decoded OsReinforce values in memory without overwriting stored manual defaults
    for (const [k, cfg] of Object.entries(OS_LABELS)) {
      const v = Number(data.os_tuning[k] ?? 0);
      state.osTuning[k] = Math.max(0, Math.min(cfg.max, Number.isFinite(v) ? Math.round(v) : 0));
    }
    state.osTuning.weapon_bay = Boolean(data.os_tuning.weapon_bay);
    state.osTuning.expansions = Array.isArray(data.os_tuning.expansions)
      ? data.os_tuning.expansions.filter((n) => typeof n === "string")
      : [];
  } else {
    // Restore stored OS Tuning when leaving an empty save for a non-empty save or demo mode
    loadOsFromStorage();
  }
  syncManualExpansions();
  renderOsControls();

  pruneInvalidLocks();
  renderLockSelectors();
  renderInventory();

  state.missionProgress = data.mission_progress || null;
  state.arenaProgress = data.arena_progress || null;
  if (state.targetMode === "campaign") renderMissionDropdown();
  const recId = state.missionProgress && state.missionProgress.recommended_mission_id;
  const recArenaId = state.arenaProgress && state.arenaProgress.recommended_arena_id;

  if (!isAutoWatch) {
    state.missionSelectionMode = "auto";
    state.arenaSelectionMode = "auto";
    if (recId && getMissionMeta(recId)) {
      if (state.targetMode === "campaign") selectMission(recId, { mode: "auto", triggerOptimize: false });
      else state.missionId = recId;
    } else {
      if (state.targetMode === "campaign") selectMission(null, { mode: "auto", triggerOptimize: false });
      else state.missionId = null;
    }
    if (recArenaId && getArenaMeta(recArenaId)) {
      if (state.targetMode === "arena") selectArena(recArenaId, { mode: "auto", triggerOptimize: false });
      else state.arenaId = recArenaId;
    } else {
      if (state.targetMode === "arena") selectArena(null, { mode: "auto", triggerOptimize: false });
      else state.arenaId = null;
    }
    if (state.targetMode === "arena") {
      renderArenaDropdown();
      renderArenaStatus();
    } else {
      renderMissionStatus();
    }
  } else if (state.targetMode === "arena") {
    if (state.arenaSelectionMode === "auto" && !state.customWeightsModified && recArenaId && getArenaMeta(recArenaId)) {
      selectArena(recArenaId, { mode: "auto", triggerOptimize: false });
    }
    if (state.missionSelectionMode === "auto" && recId && getMissionMeta(recId)) {
      state.missionId = recId;
    }
    renderArenaDropdown();
    renderArenaStatus();
  } else {
    if (state.missionSelectionMode === "auto" && !state.customWeightsModified && recId && getMissionMeta(recId)) {
      selectMission(recId, { mode: "auto", triggerOptimize: false });
    } else {
      renderMissionStatus();
    }
    if (state.arenaSelectionMode === "auto" && recArenaId && getArenaMeta(recArenaId)) {
      state.arenaId = recArenaId;
    }
  }

  if (isAutoWatch) showToast("Detected AC60000.sl2 update — re-optimized automatically!");
  runOptimize({ keepSelection: isAutoWatch });
}

async function loadLocalSave(path = null, isAutoWatch = false) {
  const seq = ++state.saveSeq;
  try {
    const url = path ? `/api/saves/load?path=${encodeURIComponent(path)}` : "/api/saves/load";
    const data = await fetchJson(url);
    if (seq !== state.saveSeq) return { ok: false, error: null, stale: true };
    state.saveHandle = null;
    $("demoSelect").value = "";
    applySaveData(data, { isAutoWatch });
    return { ok: true, error: null };
  } catch (err) {
    if (seq !== state.saveSeq) return { ok: false, error: null, stale: true };
    return { ok: false, error: err.message || "Failed to load AC60000.sl2." };
  }
}

async function parseUploadedFile(file, { isAutoWatch = false, handle = null } = {}) {
  const seq = ++state.saveSeq;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const data = await fetchJson("/api/saves/upload", { method: "POST", body: fd });
    if (seq !== state.saveSeq) return { ok: false, stale: true };
    $("demoSelect").value = "";
    applySaveData(data, { isAutoWatch });
    state.saveHandle = handle;
    if (handle) {
      state.saveMtime = file.lastModified ?? null;
      state.saveSize = file.size ?? null;
    }
    if (!isAutoWatch) showToast(`Loaded ${file.name}!`);
    return { ok: true };
  } catch (err) {
    if (seq !== state.saveSeq) return { ok: false, stale: true };
    showToast("Failed to read save file: " + err.message, 4500);
    return { ok: false, error: err.message };
  }
}

async function loadDemo(demoId) {
  const seq = ++state.saveSeq;
  const ds = $("demoSelect");
  const prevDemo = state.saveData && state.saveData.is_demo ? (state.saveData.demo_id || "") : "";
  try {
    const data = await fetchJson(`/api/demo/${encodeURIComponent(demoId)}`);
    if (seq !== state.saveSeq) return;
    data.demo_id = demoId;
    state.saveHandle = null;
    applySaveData(data);
  } catch (err) {
    if (seq !== state.saveSeq) return;
    if (ds) ds.value = prevDemo;
    showToast("Failed to load demo: " + err.message);
  }
}

function buildSig(b) {
  return b ? ALL_SLOTS.map((s) => b[s] || "").join("|") : null;
}

// keepSelection: re-select the same build after an auto-refresh instead of snapping back to #1
async function runOptimize({ keepSelection = false } = {}) {
  if (!state.saveData) return;
  const seq = ++state.optSeq;
  const prevSig = keepSelection
    ? buildSig(state.lastResults?.builds?.[state.selectedRank]?.build)
    : null;
  const btn = $("btnOptimize");
  btn.disabled = true;
  btn.textContent = "OPTIMIZING...";
  $("optimizeError").classList.add("hidden");

  try {
    const payload = {
      owned: state.saveData.owned,
      preset: state.preset,
      weights: state.weights,
      locked: state.locked,
      excluded: Array.from(state.excluded),
      leg_types: Array.from(state.legTypes),
      os_tuning: state.osTuning,
      current_build: state.saveData.equipped || null,
      top_k: 5,
      mission_id: state.targetMode === "campaign" ? state.missionId : null,
      arena_id: state.targetMode === "arena" ? state.arenaId : null,
      use_mission_preset: state.useMissionPreset,
      swap_style: state.swapStyle,
      archetype: state.archetype || null,
    };
    const res = await fetchJson("/api/optimize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (seq !== state.optSeq) return;
    state.lastResults = res;
    const keptIdx = prevSig ? (res.builds || []).findIndex((b) => buildSig(b.build) === prevSig) : -1;
    state.selectedRank = keptIdx >= 0 ? keptIdx : 0;
    renderResults();
    if ($("tab-upgrades").classList.contains("active") && state.upgradesDirty) {
      loadUpgrades();
    }
  } catch (err) {
    if (seq !== state.optSeq) return;
    markUpgradesDirty();
    state.lastResults = null;
    $("topBuildsList").innerHTML = "";
    const brief = $("missionBriefCard");
    if (brief) {
      brief.classList.add("hidden");
      brief.innerHTML = "";
    }
    $("baselineAnalysis").classList.add("hidden");
    $("compareSection").classList.add("hidden");
    $("optimizeError").textContent = "Optimization error: " + err.message;
    $("optimizeError").classList.remove("hidden");
  } finally {
    if (seq === state.optSeq) {
      btn.disabled = false;
      btn.textContent = "OPTIMIZE BUILD";
    }
  }
}

function renderAnalysisBlock(analysis, extraTitle = "") {
  if (!analysis) return "";
  const strengths = (analysis.strengths || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
  const issues = (analysis.issues || []).map((it) => {
    const cls = it.severity === "error" ? "issue-error" : (it.severity === "warn" ? "issue-warn" : "issue-info");
    const tag = it.severity === "error" ? "Error" : (it.severity === "warn" ? "Warning" : "Tip");
    return `<li class="${cls}"><strong>[${tag}]</strong> ${escapeHtml(it.text)}</li>`;
  }).join("");
  return `
    <div class="analysis-head">
      <span class="analysis-arch">${escapeHtml(extraTitle || "Build Analysis")}: <strong>${escapeHtml(analysis.archetype || "All-Rounder")}</strong></span>
    </div>
    <div class="analysis-cols">
      ${strengths ? `<ul class="reasons">${strengths}</ul>` : ""}
      ${issues ? `<ul class="analysis-issues">${issues}</ul>` : `<div class="hint-text" style="color:#a7f3d0">No assembly errors or synergy bottlenecks detected.</div>`}
    </div>
  `;
}

function isPartOwned(name) {
  const owned = state.saveData && state.saveData.owned;
  if (!name || !owned) return false;
  return Object.values(owned).some((arr) => Array.isArray(arr) && arr.includes(name));
}

function safeYouTubeUrl(url) {
  return (typeof url === "string" && /^https:\/\/www\.youtube\.com\/watch\?v=[A-Za-z0-9_-]+(&t=\d+s)?$/.test(url)) ? url : "";
}

function renderHiddenPartsHtml(hiddenParts, walkthroughUrl = "") {
  if (!Array.isArray(hiddenParts) || !hiddenParts.length) return "";
  const items = hiddenParts.map((hp) => ({ ...hp, owned: isPartOwned(hp.name) }));
  const got = items.filter((hp) => hp.owned).length;
  const total = items.length;
  const missing = total - got;
  if (missing === 0) {
    return `<div class="hidden-parts-block complete"><span class="mission-chip hp-complete">Hidden Parts: ${got}/${total} &#10003;</span></div>`;
  }
  const baseUrl = safeYouTubeUrl(walkthroughUrl).replace(/&t=\d+s$/, "");
  const rows = items
    .map((hp) => {
      const kindTxt = hp.kind ? ` <span class="hp-kind">(${escapeHtml(hp.kind)})</span>` : "";
      if (hp.owned) {
        return `<li class="hp-item collected"><span class="hp-mark">&#10003;</span> <span>${escapeHtml(hp.name)}${kindTxt}</span></li>`;
      }
      const hintTxt = hp.hint ? ` <span class="hp-hint">&mdash; ${escapeHtml(hp.hint)}</span>` : "";
      let timeLink = "";
      if (baseUrl && typeof hp.video_sec === "number" && hp.video_sec >= 0) {
        const sec = Math.floor(hp.video_sec);
        const tsUrl = sec > 0 ? `${baseUrl}&t=${sec}s` : baseUrl;
        const mm = Math.floor(sec / 60);
        const ss = String(sec % 60).padStart(2, "0");
        timeLink = ` <a class="hp-time-link" href="${escapeHtml(tsUrl)}" target="_blank" rel="noopener noreferrer">&#8599; ${mm}:${ss}</a>`;
      }
      return `<li class="hp-item missing"><span class="hp-mark">&#9675;</span> <span><strong>${escapeHtml(hp.name)}</strong>${kindTxt}${hintTxt}${timeLink}</span></li>`;
    })
    .join("");
  return `
    <div class="hidden-parts-block">
      <div class="hidden-parts-head">Hidden Parts: <strong>${got}/${total}</strong> collected (${missing} missing)</div>
      <ul class="hidden-parts-list">${rows}</ul>
    </div>
  `;
}

function renderSRankBudgetHtml(mission) {
  const sThr = mission.s_rank_threshold;
  const maxT = mission.max_clear_time;
  const chips = [];
  if (typeof sThr === "number") {
    const thrLabel = sThr < 0 ? `${fmt(sThr)} (bonus-offset)` : fmt(sThr);
    chips.push(`<span class="srank-chip"><strong>S-Rank Target:</strong> &le;${escapeHtml(thrLabel)}</span>`);
  }
  if (typeof maxT === "number" && maxT > 0) {
    const totalSec = Math.round(maxT);
    const mins = Math.floor(totalSec / 60);
    const secs = String(totalSec % 60).padStart(2, "0");
    chips.push(`<span class="srank-chip"><strong>Max Clear Time:</strong> ${mins}:${secs}</span>`);
  }
  if (mission.bullet_cost_rate === 0) {
    chips.push(`<span class="srank-chip"><strong>Ammo Cost:</strong> 0&times;</span>`);
  }
  if (mission.has_combat_logs) {
    chips.push(`<span class="srank-chip log-chip" title="Tagged in walkthrough — Combat Logs unlock Loghunt parts">Combat Logs</span>`);
  }
  if (mission.has_data_logs) {
    chips.push(`<span class="srank-chip log-chip" title="Tagged in walkthrough">Data Logs</span>`);
  }
  const safeUrl = safeYouTubeUrl(mission.walkthrough_url);
  if (safeUrl) {
    chips.push(`<a class="srank-chip guide-link" href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">S-Rank Guide &#8599;</a>`);
  }
  if (!chips.length) return "";
  const hasSRank = typeof sThr === "number" || typeof maxT === "number";
  return `
    <div class="srank-budget-block">
      <div class="srank-budget-chips">${chips.join("")}</div>
      ${hasSRank ? `<div class="hint-text">Clear time weighs heavily (+25 pts/s). Repair Kits do not penalize rank (only AP damage taken does). Checkpoint restarts cap rank at A.</div>` : ""}
    </div>
  `;
}

function renderMissionBrief(mission, warnings = []) {
  const card = $("missionBriefCard");
  if (!card) return;
  if (!mission) {
    card.classList.add("hidden");
    card.innerHTML = "";
    return;
  }
  const lenText = MISSION_LENGTH_LABELS[mission.length] || mission.length;
  const cycleTag = mission.ng_cycle && mission.ng_cycle !== "NG" ? ` • ${mission.ng_cycle}` : "";
  const boss = mission.boss;
  const warnHtml = (warnings && warnings.length)
    ? warnings.map((w) => `<div class="alert alert-warn" style="margin-top:8px;margin-bottom:0">${escapeHtml(w)}</div>`).join("")
    : "";
  const archHtml = (mission.preferred_archetypes || [])
    .map((a) => {
      const isAct = state.archetype === a ? " active" : "";
      const title = isAct ? "Click to clear archetype filter" : "Click to filter optimizer to this archetype";
      return `<button type="button" class="arch-pill arch-pill-btn${isAct}" data-arch="${escapeHtml(a)}" title="${title}">${escapeHtml(ARCHETYPE_LABELS[a] || a)}</button>`;
    })
    .join("");
  const enResNote = (typeof mission.enemy_en_resist === "number" && mission.enemy_en_resist !== 0)
    ? `<div class="hint-text" style="margin-top:6px">Note: EN resistance adjustment (${Math.round(mission.enemy_en_resist * 100)}%) is applied as a flat fight-wide estimate and does not model weak-spot or phase-shield states.</div>`
    : "";
  const hiddenPartsHtml = renderHiddenPartsHtml(mission.hidden_parts, mission.walkthrough_url);
  const sRankHtml = renderSRankBudgetHtml(mission);
  const missionRank = getMissionRank(mission.id);
  const rankChip = missionRank
    ? `<span class="mission-chip ${missionRank === "S" ? "rank-s" : "rank-other"}">Rank: ${escapeHtml(missionRank)}</span>`
    : "";

  card.innerHTML = `
    <div class="mission-brief-head">
      <div class="mission-brief-title">
        Chapter ${escapeHtml(mission.chapter)} (${escapeHtml(mission.code)}${escapeHtml(cycleTag)}): ${escapeHtml(mission.name)}
      </div>
      <div class="mission-meta-badges">
        ${rankChip}
        <span class="mission-chip">${escapeHtml(lenText)}</span>
        ${typeof mission.base_reward === "number" && mission.base_reward > 0 ? `<span class="mission-chip">${fmt(mission.base_reward)} COAM</span>` : ""}
        ${boss ? `<span class="mission-chip boss">Boss: ${escapeHtml(boss.name)}</span>` : ""}
      </div>
    </div>
    <div class="mission-brief-grid">
      <div class="mission-brief-item"><strong>Enemies:</strong> ${escapeHtml((mission.enemies && mission.enemies.summary) || "")}</div>
      <div class="mission-brief-item"><strong>Terrain:</strong> ${escapeHtml((mission.terrain && mission.terrain.summary) || "")}</div>
      ${boss ? `<div class="mission-brief-item"><strong>Boss Notes:</strong> ${escapeHtml(boss.notes || "")}</div>` : ""}
    </div>
    <div class="mission-brief-summary"><strong>Tactics:</strong> ${escapeHtml(mission.tactical_summary || "")}</div>
    ${enResNote}
    ${archHtml ? `<div class="mission-brief-archs"><span>Recommended archetypes (primary prioritized — click to filter):</span>${archHtml}</div>` : ""}
    ${sRankHtml}
    ${hiddenPartsHtml}
    ${warnHtml}
  `;
  card.querySelectorAll(".arch-pill-btn").forEach((btn) => {
    btn.onclick = () => {
      const aid = btn.dataset.arch || "";
      state.archetype = state.archetype === aid ? "" : aid;
      const sel = $("archetypeSelect");
      if (sel) sel.value = state.archetype;
      markUpgradesDirty();
      runOptimize();
    };
  });
  card.classList.remove("hidden");
}

function renderArenaBrief(arena, warnings = []) {
  const card = $("missionBriefCard");
  if (!card) return;
  if (!arena) {
    card.classList.add("hidden");
    card.innerHTML = "";
    return;
  }
  const st = arena.enemy_stats || {};
  const lo = arena.enemy_loadout || {};
  const catLabel = arena.category === "analysis" ? "Analysis (NG+ / NG++)" : "Records";
  const speedText = st.hoverSpeed ? `${fmt(st.boostSpeed, 0)} (Hover ${fmt(st.hoverSpeed, 0)})` : fmt(st.boostSpeed, 0);
  const rewardChips = [];
  if (typeof arena.first_reward_cash === "number" && arena.first_reward_cash > 0) {
    rewardChips.push(`<span class="mission-chip">1st: ${fmt(arena.first_reward_cash)} COAM</span>`);
  }
  if (typeof arena.rematch_reward_cash === "number" && arena.rematch_reward_cash > 0) {
    rewardChips.push(`<span class="mission-chip">Rematch: ${fmt(arena.rematch_reward_cash)} COAM</span>`);
  }
  if (typeof arena.first_reward_os_exp === "number" && arena.first_reward_os_exp > 0) {
    rewardChips.push(`<span class="mission-chip">OST: +${fmt(arena.first_reward_os_exp)}</span>`);
  }
  const srcChip = arena.loadout_source === "curated"
    ? `<span class="mission-chip curated" title="Curated vanilla preset (CharaInitParam row was empty/placeholder)">Curated Loadout</span>`
    : `<span class="mission-chip" title="Extracted directly from param/CharaInitParam.param">Param Data</span>`;
  const arenaGuideUrl = safeYouTubeUrl(arena.walkthrough_url);
  const arenaGuideChip = arenaGuideUrl
    ? `<a class="srank-chip guide-link" href="${escapeHtml(arenaGuideUrl)}" target="_blank" rel="noopener noreferrer">S-Rank Guide &#8599;</a>`
    : "";
  const archHtml = (arena.preferred_archetypes || [])
    .map((a) => {
      const isAct = state.archetype === a ? " active" : "";
      const title = isAct ? "Click to clear archetype filter" : "Click to filter optimizer to this archetype";
      return `<button type="button" class="arch-pill arch-pill-btn${isAct}" data-arch="${escapeHtml(a)}" title="${title}">${escapeHtml(ARCHETYPE_LABELS[a] || a)}</button>`;
    })
    .join("");
  const loadoutHtml = ALL_SLOTS.map((s) =>
    `<div class="arena-slot-chip"><strong>${escapeHtml(SLOT_LABELS[s] || s)}:</strong>${escapeHtml(lo[s] || "(NOTHING)")}</div>`
  ).join("");
  const warnHtml = (warnings && warnings.length)
    ? warnings.map((w) => `<div class="alert alert-warn" style="margin-top:8px;margin-bottom:0">${escapeHtml(w)}</div>`).join("")
    : "";

  card.innerHTML = `
    <div class="mission-brief-head">
      <div class="mission-brief-title">
        ${escapeHtml(arena.rank_label)}: ${escapeHtml(arena.pilot_name)} — ${escapeHtml(arena.ac_name)}
      </div>
      <div class="mission-meta-badges">
        <span class="mission-chip boss">${escapeHtml(catLabel)}</span>
        ${st.weakestDefense ? `<span class="mission-chip weakness">Weak vs ${escapeHtml(st.weakestDefense)}</span>` : ""}
        ${rewardChips.join("")}
        ${srcChip}
        ${arenaGuideChip}
      </div>
    </div>
    <div class="mission-brief-grid">
      <div class="mission-brief-item"><strong>Enemy AC:</strong> ${escapeHtml(st.legType || "")} (${escapeHtml(st.weightClass || "")}, ${fmt(st.totalWeight)})</div>
      <div class="mission-brief-item"><strong>AP / Stability:</strong> ${fmt(st.ap)} AP • ${fmt(st.attitudeStability)} Stab • Spd ${escapeHtml(speedText)}</div>
      <div class="mission-brief-item"><strong>Eff. AP (K/E/X):</strong> ${fmt(st.effectiveAPKinetic)} / ${fmt(st.effectiveAPEnergy)} / ${fmt(st.effectiveAPExplosive)}</div>
    </div>
    <div class="arena-loadout-grid">${loadoutHtml}</div>
    <div class="mission-brief-summary" style="margin-top:8px"><strong>Counter Tactics:</strong> ${escapeHtml(arena.tactical_summary || "")}</div>
    ${archHtml ? `<div class="mission-brief-archs"><span>Recommended archetypes (click to filter):</span>${archHtml}</div>` : ""}
    ${warnHtml}
  `;
  card.querySelectorAll(".arch-pill-btn").forEach((btn) => {
    btn.onclick = () => {
      const aid = btn.dataset.arch || "";
      state.archetype = state.archetype === aid ? "" : aid;
      const sel = $("archetypeSelect");
      if (sel) sel.value = state.archetype;
      markUpgradesDirty();
      runOptimize();
    };
  });
  card.classList.remove("hidden");
}

function renderResults() {
  const res = state.lastResults;
  const list = $("topBuildsList");
  const errBox = $("optimizeError");
  const basePanel = $("baselineAnalysis");
  list.innerHTML = "";

  if (!res || res.error) {
    if (res && res.arena) renderArenaBrief(res.arena, res.arena_warnings || []);
    else renderMissionBrief(res ? res.mission : null, res ? res.mission_warnings : []);
    errBox.textContent = (res && res.error) || "No results yet.";
    errBox.classList.remove("hidden");
    basePanel.classList.add("hidden");
    $("compareSection").classList.add("hidden");
    return;
  }
  errBox.classList.add("hidden");
  if (res.arena) renderArenaBrief(res.arena, res.arena_warnings || []);
  else renderMissionBrief(res.mission, res.mission_warnings || []);

  if (res.baseline && res.baseline.analysis) {
    const bst = res.baseline.stats || {};
    const baseScore = res.baseline.score;
    const topScore = (res.builds && res.builds[0] && typeof res.builds[0].score === "number") ? res.builds[0].score : null;
    let scoreHtml = "";
    if (typeof baseScore === "number") {
      let deltaHtml = "";
      if (topScore !== null) {
        const diff = baseScore - topScore;
        const sign = diff > 0 ? "+" : "";
        const cls = diff >= 0 ? "good" : (diff >= -5 ? "warn" : "bad");
        deltaHtml = ` <span class="score-delta ${cls}">${sign}${fmt(diff, 1)} vs #1</span>`;
      }
      scoreHtml = `<span class="score-badge">Score ${fmt(baseScore, 1)}</span>${deltaHtml}`;
    } else {
      scoreHtml = `<span class="score-badge score-badge-invalid">Invalid build</span>`;
    }
    const bd = res.baseline.score_breakdown;
    let bdHtml = "";
    if (bd && typeof bd === "object") {
      const enOff = bd.weights && bd.weights.en === 0;
      const cats = [
        ["AP", bd.ap, false],
        ["Stab", bd.stability, false],
        ["Speed", bd.speed, false],
        [enOff ? "EN (off)" : "EN", bd.en, enOff],
        ["Stagger", bd.stagger, false],
        ["Dmg", bd.damage, false],
      ];
      const fmtSigned = (v) => `${v > 0 ? "+" : ""}${fmt(v, 1)}`;
      const adjChips = [`<span class="score-adj-chip">Adjustments: <strong>${fmtSigned(bd.adjustments || 0)}</strong></span>`];
      if (bd.required_bonus) adjChips.push(`<span class="score-adj-chip">Required weapon: <strong>${fmtSigned(bd.required_bonus)}</strong></span>`);
      if (bd.empty_penalty) adjChips.push(`<span class="score-adj-chip bad">Empty slots: <strong>${fmtSigned(bd.empty_penalty)}</strong></span>`);
      bdHtml = `
        <div class="score-breakdown">
          <div class="score-bd-grid">
            ${cats.map(([label, val, muted]) => `<div class="score-bd-cell${muted ? " muted" : ""}"><span>${escapeHtml(label)}</span><strong>${fmt(val, 1)}</strong></div>`).join("")}
          </div>
          <div class="score-adj-chips">${adjChips.join("")}</div>
        </div>
      `;
    }
    const archList = (res.analyzed_archetypes || []).map((a) => `<span class="arch-pill">${escapeHtml(a)}</span>`).join("");
    const ownedFcs = (state.saveData && state.saveData.owned && Array.isArray(state.saveData.owned.fcs)) ? state.saveData.owned.fcs : [];
    const fcsSummary = ownedFcs.length
      ? `<div class="hint-text" style="margin-top:6px">Owned FCS (${ownedFcs.length}): ${escapeHtml(ownedFcs.join(", "))}</div>`
      : "";
    const expLabel = bst.expansion || "(NOTHING)";
    basePanel.innerHTML = `
      <div class="panel-title">
        <span>Current Build Diagnosis</span>
        <span class="baseline-score-wrap">${scoreHtml}</span>
      </div>
      <div class="hint-text" style="margin:2px 0 8px">${escapeHtml(bst.legType || "")} • ${escapeHtml(bst.weightClass || "")} (${fmt(bst.totalWeight)}) • Expansion: <strong>${escapeHtml(expLabel)}</strong></div>
      ${bdHtml}
      ${renderAnalysisBlock(res.baseline.analysis, "Detected Archetype")}
      ${archList ? `<div class="arch-pills"><span>Scanned archetypes:</span>${archList}</div>` : ""}
      ${fcsSummary}
    `;
    basePanel.classList.remove("hidden");
  } else {
    basePanel.classList.add("hidden");
  }

  res.builds.forEach((b, idx) => {
    const st = b.stats;
    const card = document.createElement("div");
    card.className = "build-card" + (idx === state.selectedRank ? " selected" : "");
    const titleLabel = b.archetype_label ? `${b.archetype_label} (${st.legType})` : (st.legType || "AC");
    const hoverNote = st.hoverSpeed ? ` • Hover ${fmt(st.hoverSpeed, 0)}` : "";
    const dwNote = st.isDeadweight ? ` • ⚠ Deadweight` : "";
    card.innerHTML = `
      <div class="build-card-head">
        <span class="rank-badge">#${b.rank} • ${escapeHtml(titleLabel)}</span>
        <span class="score-badge">Score ${fmt(b.score, 1)}</span>
      </div>
      <div class="mini-stats">
        <div><label>AP</label><strong>${fmt(st.ap)}</strong></div>
        <div><label>Speed</label><strong>${fmt(st.boostSpeed, 0)}</strong></div>
        <div><label>D.DPS</label><strong>${fmt(st.directDps, 0)}</strong></div>
        <div><label>Stagger</label><strong>${fmt(st.accImpactPerSec, 0)}</strong></div>
      </div>
      <div class="card-weapons">
        <strong>R:</strong> ${fmtWeapon(b.build.rightArm)} / ${fmtWeapon(b.build.rightBack)}<br/>
        <strong>L:</strong> ${fmtWeapon(b.build.leftArm)} / ${fmtWeapon(b.build.leftBack)}
      </div>
      <div class="card-frame">
        ${escapeHtml(st.weightClass || "")} (${fmt(st.totalWeight)})${escapeHtml(hoverNote)}${escapeHtml(dwNote)}<br/>
        ${escapeHtml(b.build.head)} • ${escapeHtml(b.build.core)} • ${escapeHtml(b.build.arms)} • ${escapeHtml(b.build.legs)}<br/>
        FCS: ${escapeHtml(b.build.fcs)} • Gen: ${escapeHtml(b.build.generator)}${st.legType === "Tank" ? "" : ` • Bst: ${escapeHtml(b.build.booster)}`}
      </div>
      <ul class="reasons">
        ${b.reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
      </ul>
    `;
    card.onclick = () => {
      state.selectedRank = idx;
      renderResults();
    };
    list.appendChild(card);
  });

  renderCompareDetail();
}

function formatBuildMarkdown(chosen) {
  const st = chosen.stats || {};
  const extra = [];
  if (st.hoverSpeed) extra.push(`**Hover:** ${fmt(st.hoverSpeed, 1)}`);
  if (st.enChargeEnLoadPeak > 0) extra.push(`**Charge EN Eff:** ${fmt(st.enChargeSupplyEff)}`);
  if (st.bestChargeDirectDps > 0) extra.push(`**Best Chg D.DPS:** ${fmt(st.bestChargeDirectDps, 1)}`);
  if (st.totalAmmoCost > 0) extra.push(`**Max Ammo Cost:** ${fmt(st.totalAmmoCost)} COAM`);
  const lines = [
    `## AC6 Build #${chosen.rank} — ${chosen.archetype_label || st.legType || "AC"} (Score ${fmt(chosen.score, 1)})`,
    `- **AP:** ${fmt(st.ap)} | **Speed:** ${fmt(st.boostSpeed, 1)} | **Direct DPS:** ${fmt(st.directDps, 1)} | **Acc. Impact/s:** ${fmt(st.accImpactPerSec, 1)} | **EN Eff:** ${fmt(st.enSupplyEfficiency)}`,
    `- **Weight:** ${fmt(st.totalWeight)} (${st.weightClass || ""}) | **Legs:** ${st.legType || ""}${extra.length ? " | " + extra.join(" | ") : ""}`,
    "",
    ...ALL_SLOTS.map((s) => `- **${SLOT_LABELS[s]}:** ${chosen.build[s] || "(NOTHING)"}`),
  ];
  return lines.join("\n");
}

function renderLoadBar(label, cur, limit) {
  const rawPct = limit > 0 ? (cur / limit) * 100 : 0;
  const barPct = Math.min(100, rawPct);
  const cls = cur > limit ? "over" : (rawPct > 92 ? "warn" : "");
  return `
    <div class="load-bar-box">
      <div class="load-bar-top">
        <span>${label}</span>
        <strong>${fmt(cur)} / ${fmt(limit)} (${fmt(rawPct, 0)}%)</strong>
      </div>
      <div class="bar-track"><div class="bar-fill ${cls}" style="width:${barPct}%"></div></div>
    </div>
  `;
}

function renderCompareDetail() {
  const res = state.lastResults;
  const sec = $("compareSection");
  if (!res || !res.builds.length) {
    sec.classList.add("hidden");
    return;
  }
  sec.classList.remove("hidden");

  const chosen = res.builds[state.selectedRank] || res.builds[0];
  const base = res.baseline;
  const targetSel = $("compareTargetSelect");
  if (targetSel) {
    const opts = [];
    if (base && base.stats) opts.push({ value: "baseline", label: "Current Build" });
    res.builds.forEach((b, idx) => {
      if (idx !== state.selectedRank) opts.push({ value: `rank:${idx}`, label: `Build #${b.rank}` });
    });
    if (!opts.some((o) => o.value === state.compareTarget)) {
      state.compareTarget = opts.length ? opts[0].value : "baseline";
    }
    targetSel.innerHTML = opts.map((o) => `<option value="${escapeHtml(o.value)}">${escapeHtml(o.label)}</option>`).join("");
    targetSel.value = state.compareTarget;
    targetSel.onchange = () => {
      state.compareTarget = targetSel.value;
      renderCompareDetail();
    };
  }
  const copyBtn = $("btnCopyBuild");
  if (copyBtn) {
    copyBtn.onclick = async () => {
      const text = formatBuildMarkdown(chosen);
      try {
        await navigator.clipboard.writeText(text);
        showToast(`Copied Build #${chosen.rank} summary!`);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        const copied = typeof document.execCommand === "function" && document.execCommand("copy");
        ta.remove();
        showToast(copied ? `Copied Build #${chosen.rank} summary!` : "Clipboard copy failed — copy manually.");
      }
    };
  }

  let refObj = base;
  let refLabel = "Current";
  if (state.compareTarget.startsWith("rank:")) {
    const rIdx = Number(state.compareTarget.slice(5));
    if (res.builds[rIdx]) {
      refObj = res.builds[rIdx];
      refLabel = `Build #${refObj.rank}`;
    }
  }
  const baseBuild = refObj ? refObj.build : {};
  const baseStats = refObj ? refObj.stats : null;
  const st = chosen.stats;

  $("compareTitle").textContent = `Build #${chosen.rank} Details (Score ${fmt(chosen.score, 1)})` +
    (refObj && refObj.score !== null ? ` vs ${refLabel} (Score ${fmt(refObj.score, 1)})` : "");

  // 12-slot parts grid
  $("partsDetailGrid").innerHTML = ALL_SLOTS.map((slot) => {
    const name = chosen.build[slot] || "(NOTHING)";
    const prev = baseBuild[slot] || "(NOTHING)";
    const changed = baseStats && name !== prev;
    return `
      <div class="part-slot-box${changed ? " changed" : ""}">
        <div class="part-slot-label">
          <span>${SLOT_LABELS[slot]}</span>
          ${changed ? `<span style="color:var(--accent)">DIFF</span>` : ""}
        </div>
        <div class="part-slot-name">${escapeHtml(name)}</div>
        ${changed ? `<div class="part-slot-prev">${escapeHtml(refLabel)}: ${escapeHtml(prev)}</div>` : ""}
      </div>
    `;
  }).join("");

  // Load limit bars
  $("loadBars").innerHTML =
    renderLoadBar("Arms Load", st.totalArmsLoad, st.armsLoadLimit) +
    renderLoadBar("Legs Load", st.totalLoad, st.loadLimit) +
    renderLoadBar("EN Load / Output", st.enLoad, st.enOutput) +
    (st.enChargeEnLoadPeak > 0
      ? renderLoadBar("EN Load (1 Charge Peak)", st.enLoad + st.enChargeEnLoadPeak, st.enOutput)
      : "");

  const cmpAn = $("compareAnalysis");
  if (chosen.analysis) {
    const hoverLine = st.hoverSpeed ? ` • Tetrapod Hover: ${fmt(st.hoverSpeed, 1)} / Hover QB: ${fmt(st.hoverQBSpeed, 1)}` : "";
    const chgLine = st.enChargeEnLoadPeak > 0
      ? ` • Charge EN Eff: ${fmt(st.enChargeSupplyEff)}`
      : "";
    const extraBits = [];
    if (st.bestChargeDirectDps > 0) extraBits.push(`Best Chg D.DPS: ${fmt(st.bestChargeDirectDps, 0)}`);
    if (st.scanStandbyTime > 0) extraBits.push(`Scan CD: ${fmt(st.scanStandbyTime, 1)}s`);
    if (st.systemRecovery > 0) extraBits.push(`Sys Rec: ${fmt(st.systemRecovery, 0)}`);
    if (st.primaryRangeBand === "mid" || st.primaryRangeBand === "long") extraBits.push("Tip: Soft Lock locks ~2.3–3× faster at >130m");
    const metaLine = extraBits.length ? ` • ${extraBits.join(" • ")}` : "";
    cmpAn.innerHTML = renderAnalysisBlock(chosen.analysis, `Build #${chosen.rank} Analysis${hoverLine}${chgLine}${metaLine}`);
    cmpAn.classList.remove("hidden");
  } else {
    cmpAn.classList.add("hidden");
  }

  // Comparison table
  const rows = STAT_ROWS.map(([key, label, higherBetter, dec]) => {
    const newVal = st[key];
    const oldVal = baseStats ? baseStats[key] : null;
    const deltaHtml = (oldVal !== null && oldVal !== undefined && newVal !== null && newVal !== undefined)
      ? fmtDeltaCell(newVal - oldVal, dec, higherBetter)
      : `<td class="num">—</td>`;
    return `
      <tr>
        <td>${label}</td>
        <td class="num">${oldVal !== null ? fmt(oldVal, dec) : "—"}</td>
        <td class="num"><strong>${fmt(newVal, dec)}</strong></td>
        ${deltaHtml}
      </tr>
    `;
  }).join("");

  $("compareTableWrap").innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Stat</th>
          <th style="text-align:right">${escapeHtml(refLabel)}</th>
          <th style="text-align:right">Build #${chosen.rank}</th>
          <th style="text-align:right">Delta</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

async function loadUpgrades() {
  if (!state.saveData) return;
  const seq = ++state.upgradeSeq;
  const wrap = $("upgradesContent");
  wrap.innerHTML = `<p class="empty-msg">Analyzing worthwhile upgrade parts...</p>`;
  $("dreamBuildPanel").classList.add("hidden");
  const comboWrap = $("comboUpgradesWrap");
  if (comboWrap) {
    comboWrap.classList.add("hidden");
    comboWrap.innerHTML = "";
  }

  try {
    const res = await fetchJson("/api/upgrades", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        owned: state.saveData.owned,
        preset: state.preset,
        weights: state.weights,
        locked: state.locked,
        excluded: Array.from(state.excluded),
        leg_types: Array.from(state.legTypes),
        os_tuning: state.osTuning,
        mission_id: state.targetMode === "campaign" ? state.missionId : null,
        arena_id: state.targetMode === "arena" ? state.arenaId : null,
        use_mission_preset: state.useMissionPreset,
        swap_style: state.swapStyle,
        archetype: state.archetype || null,
        max_chapter: ($("upgradeChapterFilter") && $("upgradeChapterFilter").value) ? Number($("upgradeChapterFilter").value) : null,
        sort_by: ($("upgradeSortSelect") && $("upgradeSortSelect").value) || "score",
        current_build: (state.saveData && state.saveData.equipped) || null,
      }),
    });
    if (seq !== state.upgradeSeq) return;
    const mPrefix = res.arena
      ? `[Analyzing for Arena ${res.arena.rank_label}: ${res.arena.pilot_name}] `
      : (res.mission ? `[Analyzing for ${res.mission.name}] ` : "");
    $("upgradeNote").textContent = mPrefix + (res.note || "");

    if (res.error) {
      wrap.innerHTML = `<div class="alert alert-warn">${escapeHtml(res.error)}</div>`;
      return;
    }
    state.upgradesDirty = false;

    const warnHtml = [...(res.mission_warnings || []), ...(res.arena_warnings || [])]
      .map((w) => `<div class="alert alert-warn">${escapeHtml(w)}</div>`)
      .join("");

    const ownedSwapsHtml = (res.owned_swaps && res.owned_swaps.length > 0)
      ? `<div class="panel" style="margin-bottom:12px">
          <div class="panel-title">Quick 1-Part Fixes (Already Owned)</div>
          <table><thead><tr><th>Slot</th><th>Swap</th><th style="text-align:right">Score Gain</th></tr></thead><tbody>` +
        res.owned_swaps.map((sw) =>
          `<tr><td>${escapeHtml(SLOT_LABELS[sw.slot] || sw.slot)}</td><td>${escapeHtml(sw.from_part)} → <strong>${escapeHtml(sw.to_part)}</strong></td><td class="num good">+${fmt(sw.score_delta, 1)}</td></tr>`
        ).join("") +
        `</tbody></table></div>`
      : "";

    if (!res.single_upgrades || res.single_upgrades.length === 0) {
      wrap.innerHTML = warnHtml + ownedSwapsHtml + `<p class="empty-msg">Your owned parts are already well-optimized for this preset (no single-slot swap significantly improves score).</p>`;
    } else {
      const fmtUnlock = (u) => {
        if (u.unlock_source === "starter") return "Starter";
        if (u.unlock_chapter) return `Ch.${u.unlock_chapter} Shop`;
        if (u.unlock_source === "reward_or_loghunt") return "Reward / Loghunt";
        return "Hidden / Special";
      };
      const rows = res.single_upgrades.map((u) => `
        <tr>
          <td>${escapeHtml(SLOT_LABELS[u.slot] || u.slot)}</td>
          <td><strong>${escapeHtml(u.part)}</strong><div class="hint-text" style="margin:0">${escapeHtml(u.description || u.manufacturer)} • ${escapeHtml(fmtUnlock(u))}</div></td>
          <td>${escapeHtml(u.replaces || "—")}</td>
          <td class="num">${typeof u.price_coam === "number" ? fmt(u.price_coam) : "—"}</td>
          <td class="num good">+${fmt(u.score_delta, 2)}${u.score_per_100k_coam !== null && u.score_per_100k_coam !== undefined ? `<div class="hint-text" style="margin:0">${fmt(u.score_per_100k_coam, 1)}/100k</div>` : ""}</td>
          ${fmtDeltaCell(u.delta_ap, 0)}
          ${fmtDeltaCell(u.delta_speed, 1)}
          ${fmtDeltaCell(u.delta_dps, 1)}
          ${fmtDeltaCell(u.delta_stagger, 1)}
          ${fmtDeltaCell(u.delta_en, 0)}
        </tr>
      `).join("");
      wrap.innerHTML = warnHtml + ownedSwapsHtml + `
        <table>
          <thead>
            <tr>
              <th>Slot</th>
              <th>Recommended Part</th>
              <th>Replaces</th>
              <th style="text-align:right">COAM</th>
              <th style="text-align:right">Score</th>
              <th style="text-align:right">AP</th>
              <th style="text-align:right">Speed</th>
              <th style="text-align:right">D.DPS</th>
              <th style="text-align:right">Stagger</th>
              <th style="text-align:right">EN Eff</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      `;
    }

    if (comboWrap && Array.isArray(res.combo_upgrades) && res.combo_upgrades.length > 0) {
      const crows = res.combo_upgrades.map((c) => {
        const pairTxt = (c.parts || []).map((p) => `${escapeHtml(SLOT_LABELS[p.slot] || p.slot)}: <strong>${escapeHtml(p.part)}</strong>`).join("<br/>");
        const repTxt = (c.parts || []).map((p) => escapeHtml(p.replaces || "—")).join("<br/>");
        return `
          <tr>
            <td>${pairTxt}</td>
            <td>${repTxt}</td>
            <td class="num">${typeof c.total_price_coam === "number" ? fmt(c.total_price_coam) : "—"}</td>
            <td class="num good">+${fmt(c.score_delta, 2)}${c.score_per_100k_coam !== null && c.score_per_100k_coam !== undefined ? `<div class="hint-text" style="margin:0">${fmt(c.score_per_100k_coam, 1)}/100k</div>` : ""}</td>
            ${fmtDeltaCell(c.delta_ap, 0)}
            ${fmtDeltaCell(c.delta_speed, 1)}
            ${fmtDeltaCell(c.delta_dps, 1)}
            ${fmtDeltaCell(c.delta_stagger, 1)}
            ${fmtDeltaCell(c.delta_en, 0)}
          </tr>
        `;
      }).join("");
      comboWrap.innerHTML = `
        <div class="panel-title" style="margin-bottom:6px">2-Part Combo Upgrades (Stronger Than Any Single Swap)</div>
        <table>
          <thead>
            <tr>
              <th>Recommended Pair</th>
              <th>Replaces</th>
              <th style="text-align:right">COAM</th>
              <th style="text-align:right">Score</th>
              <th style="text-align:right">AP</th>
              <th style="text-align:right">Speed</th>
              <th style="text-align:right">D.DPS</th>
              <th style="text-align:right">Stagger</th>
              <th style="text-align:right">EN Eff</th>
            </tr>
          </thead>
          <tbody>${crows}</tbody>
        </table>
      `;
      comboWrap.classList.remove("hidden");
    }

    if (res.dream_build) {
      const db = res.dream_build;
      const missing = db.missing_parts || [];
      $("dreamBuildPanel").classList.remove("hidden");
      $("dreamBuildContent").innerHTML = `
        <p class="hint-text" style="margin-bottom:8px">
          Target Score: <strong style="color:var(--accent)">${fmt(db.score, 1)}</strong>
          (vs current best: <strong>${res.owned_best ? fmt(res.owned_best.score, 1) : "—"}</strong>) •
          AP ${fmt(db.stats.ap)} • Speed ${fmt(db.stats.boostSpeed, 0)} • Direct DPS ${fmt(db.stats.directDps, 0)} • Acc. Impact ${fmt(db.stats.accImpactPerSec, 0)}
        </p>
        <div class="parts-detail-grid">
          ${ALL_SLOTS.map((s) => `
            <div class="part-slot-box">
              <div class="part-slot-label"><span>${SLOT_LABELS[s]}</span></div>
              <div class="part-slot-name">${escapeHtml(db.build[s] || "(NOTHING)")}</div>
            </div>
          `).join("")}
        </div>
        ${missing.length ? `<div><strong style="font-size:12px">Missing parts (${missing.length}):</strong><br/>${missing.map((m) => `<span class="missing-chip">${escapeHtml(SLOT_LABELS[m.slot] || m.slot)}: ${escapeHtml(m.part)}</span>`).join("")}</div>` : `<p class="hint-text" style="color:var(--good)">You already own every part in this Dream Build!</p>`}
      `;
    }
  } catch (err) {
    if (seq !== state.upgradeSeq) return;
    wrap.innerHTML = `<div class="alert alert-warn">Upgrade analysis error: ${escapeHtml(err.message)}</div>`;
  }
}

function renderInventory() {
  if (!state.saveData) return;
  const q = ($("invFilter").value || "").trim().toLowerCase();
  const eq = state.saveData.equipped || {};
  $("invMetaText").textContent =
    `Source: ${state.saveData.source} • ${state.saveData.unique_parts_count} unique parts (Right/Left hands tracked separately).`;

  const grid = $("inventoryGrid");
  grid.innerHTML = "";
  const warnings = Array.isArray(state.saveData.warnings) ? state.saveData.warnings : [];
  if (warnings.length) {
    const warnBox = document.createElement("div");
    warnBox.className = "alert alert-warn";
    warnBox.style.gridColumn = "1 / -1";
    warnBox.innerHTML = warnings.map((w) => escapeHtml(w)).join("<br/>");
    grid.appendChild(warnBox);
  }
  for (const slot of ALL_SLOTS) {
    const items = (state.saveData.owned[slot] || []).filter((n) => !q || n.toLowerCase().includes(q));
    if (q && items.length === 0) continue;
    const cat = document.createElement("div");
    cat.className = "inv-cat";
    cat.innerHTML = `<h3>${SLOT_LABELS[slot]} (${items.length})</h3>`;
    if (items.length === 0) {
      cat.innerHTML += `<div class="hint-text">${slot === "expansion" ? "Expansions are unlocked via OS Tuning (toggle in the OS Tuning panel on the left)" : "No parts owned"}</div>`;
    } else {
      for (const name of items) {
        const isEq = eq[slot] === name;
        const row = document.createElement("div");
        row.className = "inv-item" + (isEq ? " equipped" : "");
        row.innerHTML = `
          <span>${escapeHtml(name)}${isEq ? " ★" : ""}</span>
          <span class="inv-actions">
            <button class="inv-btn" data-act="lock" title="Lock this part">Lock</button>
            <button class="inv-btn" data-act="exc" title="Exclude this part">Exclude</button>
          </span>
        `;
        row.querySelector('[data-act="lock"]').onclick = () => {
          const { message } = applySlotLock(slot, name);
          showToast(message ? `Locked ${SLOT_LABELS[slot]}: ${name} (${message})` : `Locked ${SLOT_LABELS[slot]}: ${name}`);
        };
        row.querySelector('[data-act="exc"]').onclick = () => {
          const unlocked = excludePart(name);
          showToast(unlocked ? `Excluded (and unlocked): ${name}` : `Excluded: ${name}`);
        };
        cat.appendChild(row);
      }
    }
    grid.appendChild(cat);
  }
}

function setupTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $("tab-" + btn.dataset.tab).classList.add("active");
      if (btn.dataset.tab === "upgrades" && state.upgradesDirty) {
        loadUpgrades();
      }
    };
  });
}

let watchingSave = false;

async function checkWatchedSaveOnce() {
  const watchEl = $("watchSave");
  if (document.hidden || watchingSave || !watchEl || !watchEl.checked) return;
  if (state.saveHandle) {
    const checkedHandle = state.saveHandle;
    watchingSave = true;
    try {
      const file = await checkedHandle.getFile();
      if (state.saveHandle !== checkedHandle || !watchEl.checked) return;
      if (file.lastModified !== state.saveMtime || file.size !== state.saveSize) {
        await parseUploadedFile(file, { isAutoWatch: true, handle: checkedHandle });
      }
    } catch {} finally {
      watchingSave = false;
    }
    return;
  }
  const checkedPath = state.savePath;
  if (!checkedPath) return;
  watchingSave = true;
  try {
    const info = await fetchJson(`/api/saves/check?path=${encodeURIComponent(checkedPath)}`);
    if (state.savePath !== checkedPath || !watchEl.checked) return;
    if (info.exists && (info.mtime !== state.saveMtime || info.size !== state.saveSize)) {
      await loadLocalSave(checkedPath, true);
    }
  } catch {} finally {
    watchingSave = false;
  }
}

function startSaveWatcher() {
  setInterval(() => {
    checkWatchedSaveOnce();
  }, 6000);
}

async function init() {
  loadOsFromStorage();
  loadSwapStyleFromStorage();
  state.meta = await fetchJson("/api/meta");
  state.legMeta = new Map((state.meta.catalog.Legs || []).map((p) => [p.name, p.legType]));
  state.unitMeleeDesc = new Map(
    (state.meta.catalog.Unit || []).filter((p) => p.isMelee && p.desc).map((p) => [p.name, p.desc])
  );

  // Populate demo dropdown
  const ds = $("demoSelect");
  for (const d of state.meta.demo_presets) {
    const opt = document.createElement("option");
    opt.value = d.id;
    opt.textContent = d.label;
    ds.appendChild(opt);
  }
  ds.onchange = () => {
    if (ds.value) loadDemo(ds.value);
  };

  // Populate archetype filter dropdown
  const archSel = $("archetypeSelect");
  if (archSel && Array.isArray(state.meta.archetypes)) {
    for (const a of state.meta.archetypes) {
      const opt = document.createElement("option");
      opt.value = a.id;
      opt.textContent = a.label;
      archSel.appendChild(opt);
    }
    archSel.value = state.archetype || "";
    archSel.onchange = () => {
      state.archetype = archSel.value || "";
      markUpgradesDirty();
      runOptimize();
    };
  }

  // Populate Weapon Bay swap style selector from /api/meta (keeping HTML fallback options)
  const swapSel = $("swapStyleSelect");
  if (swapSel) {
    if (Array.isArray(state.meta.swap_styles) && state.meta.swap_styles.length) {
      swapSel.innerHTML = "";
      for (const s of state.meta.swap_styles) {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = s.label;
        swapSel.appendChild(opt);
      }
    }
    swapSel.value = state.swapStyle;
    swapSel.onchange = () => {
      state.swapStyle = VALID_SWAP_STYLES.has(swapSel.value) ? swapSel.value : "balanced";
      saveSwapStyleToStorage();
      const dropped = pruneInvalidLocks();
      if (dropped.length) {
        showToast(`Cleared invalid lock(s): ${dropped.map((s) => SLOT_LABELS[s] || s).join(", ")}.`);
      }
      renderLockSelectors();
      markUpgradesDirty();
      runOptimize();
    };
  }

  // Init weights & leg types
  const p0 = state.meta.presets.find((p) => p.id === state.preset) || state.meta.presets[0];
  state.weights = { ...p0.weights };
  state.legTypes = new Set(state.meta.leg_types);

  renderMissionDropdown();
  renderMissionStatus();
  renderPresets();
  renderSliders();
  renderLegTypes();
  renderOsControls();
  renderExcludeTags();
  populateAllPartsDatalist();
  setupTabs();

  // Wire controls
  const bCamp = $("btnModeCampaign");
  const bArena = $("btnModeArena");
  if (bCamp) bCamp.onclick = () => switchTargetMode("campaign", { triggerOptimize: true });
  if (bArena) bArena.onclick = () => switchTargetMode("arena", { triggerOptimize: true });
  if (bCamp && bArena) {
    const onTabKey = (e, other, mode) => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        switchTargetMode(mode, { triggerOptimize: true });
        if (typeof other.focus === "function") other.focus();
      }
    };
    bCamp.onkeydown = (e) => onTabKey(e, bArena, "arena");
    bArena.onkeydown = (e) => onTabKey(e, bCamp, "campaign");
  }
  $("missionSelect").onchange = (e) => {
    const val = e.target.value || null;
    if (state.targetMode === "arena") selectArena(val, { mode: "manual", triggerOptimize: true });
    else selectMission(val, { mode: "manual", triggerOptimize: true });
  };
  $("btnUseSaveMission").onclick = () => {
    if (state.targetMode === "arena") {
      const recA = state.arenaProgress && state.arenaProgress.recommended_arena_id;
      if (recA) selectArena(recA, { mode: "auto", triggerOptimize: true });
    } else {
      const recId = state.missionProgress && state.missionProgress.recommended_mission_id;
      if (recId) selectMission(recId, { mode: "auto", triggerOptimize: true });
    }
  };
  $("btnOptimize").onclick = () => runOptimize();
  $("btnRefreshUpgrades").onclick = () => loadUpgrades();
  if ($("upgradeChapterFilter")) $("upgradeChapterFilter").onchange = () => loadUpgrades();
  if ($("upgradeSortSelect")) $("upgradeSortSelect").onchange = () => loadUpgrades();
  const isStaticPages = Boolean(state.meta.is_static_pages);
  const canPickFile = typeof window !== "undefined" && typeof window.showOpenFilePicker === "function";
  const autoLoadBtn = $("btnAutoLoad");
  const watchEl = $("watchSave");
  if (isStaticPages) {
    if (canPickFile) {
      autoLoadBtn.textContent = "Watch .sl2";
      autoLoadBtn.title = "Pick AC60000.sl2 to auto-refresh when the game saves (Chrome/Edge)";
      watchEl.disabled = false;
      watchEl.title = "Auto-detect changes in the selected AC60000.sl2 file";
      autoLoadBtn.onclick = async () => {
        try {
          const [handle] = await window.showOpenFilePicker({
            types: [{ description: "AC6 Save File", accept: { "application/octet-stream": [".sl2"] } }],
            multiple: false,
          });
          if (!handle) return;
          const file = await handle.getFile();
          await parseUploadedFile(file, { handle });
        } catch (err) {
          if (err && err.name === "AbortError") return;
          showToast("Failed to open save file: " + (err.message || err), 4500);
        }
      };
    } else {
      const tip = "Auto-refresh requires Chrome/Edge (File System Access API). Use Upload .sl2 instead.";
      watchEl.checked = false;
      watchEl.disabled = true;
      watchEl.title = tip;
      if (watchEl.parentElement) watchEl.parentElement.title = tip;
      autoLoadBtn.textContent = "Pick .sl2";
      autoLoadBtn.title = "Select AC60000.sl2 from your computer";
      autoLoadBtn.onclick = () => $("fileUpload").click();
    }
  } else {
    autoLoadBtn.onclick = async () => {
      const res = await loadLocalSave();
      if (res.stale) return;
      showToast(res.ok ? "Reloaded AC60000.sl2!" : (res.error || "Default AC60000.sl2 not found on this PC."), 4000);
    };
  }
  $("btnClearLocks").onclick = () => {
    state.locked = {};
    renderLockSelectors();
    markUpgradesDirty();
  };
  $("btnClearExcludes").onclick = () => {
    state.excluded.clear();
    renderExcludeTags();
    markUpgradesDirty();
  };
  $("btnAddExclude").onclick = () => {
    const v = $("excludeSearch").value.trim();
    if (!v) return;
    const allNames = new Map();
    for (const items of Object.values(state.meta.catalog)) {
      for (const p of items) allNames.set(p.name.toLowerCase(), p.name);
    }
    const canonical = allNames.get(v.toLowerCase());
    if (!canonical) {
      showToast(`Unknown part: "${v}". Pick a name from the suggestions.`);
      return;
    }
    excludePart(canonical);
    $("excludeSearch").value = "";
  };
  $("excludeSearch").onkeydown = (e) => {
    if (e.key === "Enter") $("btnAddExclude").click();
  };
  $("invFilter").oninput = () => renderInventory();

  $("fileUpload").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      await parseUploadedFile(file, { handle: null });
    } finally {
      e.target.value = "";
    }
  };

  // Auto-load local Steam save when present, fallback to Demo Chapter 1 (avoids noisy 404 on fresh machines)
  const loaded = state.meta.has_local_save ? await loadLocalSave() : null;
  if (!loaded || (!loaded.ok && !loaded.stale)) {
    $("demoSelect").value = "chapter1";
    await loadDemo("chapter1");
    showToast("No Steam save found — switched to Demo mode.");
  }
  startSaveWatcher();
}

if (typeof document !== "undefined" && typeof module === "undefined") {
  init().catch((err) => {
    $("saveStatus").textContent = "Initialization error: " + err.message;
    $("saveStatus").className = "status-pill warn";
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    state,
    fmtDeltaCell,
    renderLoadBar,
    loadOsFromStorage,
    loadSwapStyleFromStorage,
    applySaveData,
    runOptimize,
    applySlotLock,
    excludePart,
    getSlotOptions,
    syncManualExpansions,
    switchTargetMode,
    selectMission,
    selectArena,
    renderArenaDropdown,
    renderArenaBrief,
    isPartOwned,
    renderHiddenPartsHtml,
    renderMissionBrief,
    renderResults,
    renderPresets,
    renderSliders,
    checkWatchedSaveOnce,
    init,
  };
}

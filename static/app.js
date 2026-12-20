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
  ap: "AP / Bền",
  speed: "Tốc độ / QB",
  stagger: "Stagger",
  damage: "Sát thương",
  en: "EN / Hồi",
  stability: "Stability",
};

const MISSION_LENGTH_LABELS = {
  short: "Màn ngắn",
  medium: "Màn trung bình",
  long: "Màn dài (cần giữ đạn/AP)",
};

const ARCHETYPE_LABELS = {
  melee_rush: "Cận chiến Stagger & Melee",
  mid_kinetic: "Song súng Tầm trung",
  energy_spec: "Chuyên gia Energy (VE-20)",
  tetra_artillery: "Tetrapod Hover Pháo nặng",
  tank_juggernaut: "Tank Càn quét",
  missile_kite: "Cơ động Missile / AoE",
  pulse_breaker: "Phá Pulse Shield",
};

const OS_LABELS = {
  kinetic: { label: "Kinetic (+3%/cấp)", max: 5 },
  explosive: { label: "Explosive (+3%/cấp)", max: 5 },
  energy: { label: "Energy (+3%/cấp)", max: 5 },
  melee: { label: "Melee (+5%/cấp)", max: 3 },
  direct_hit: { label: "Direct Hit (+5%/cấp)", max: 3 },
  mitigation: { label: "ACS Giảm ST (+3%)", max: 5 },
};

const STAT_ROWS = [
  ["ap", "AP", true, 0],
  ["effectiveAP", "Effective AP (avg)", true, 0],
  ["defKinetic", "Anti-Kinetic Defense", true, 0],
  ["defEnergy", "Anti-Energy Defense", true, 0],
  ["defExplosive", "Anti-Explosive Defense", true, 0],
  ["attitudeStability", "Attitude Stability", true, 0],
  ["attitudeRecovery", "Attitude Recovery", true, 1],
  ["boostSpeed", "Boost Speed", true, 1],
  ["qbSpeed", "QB Speed", true, 1],
  ["qbReloadTime", "QB Reload Time (s)", false, 2],
  ["qbENConsumption", "QB EN Consumption", false, 0],
  ["maxConsecQB", "Max Consecutive QB", true, 0],
  ["abSpeed", "Assault Boost Speed", true, 1],
  ["abENConsumption", "AB EN Consumption / s", false, 0],
  ["maxABDuration", "Max Assault Boost (s)", true, 1],
  ["upwardSpeed", "Upward Speed", true, 1],
  ["enCapacity", "EN Capacity", true, 0],
  ["enOutput", "EN Output", true, 0],
  ["enSupplyEfficiency", "EN Supply Efficiency", true, 0],
  ["enRedlineDelay", "EN Redline Delay (s)", false, 2],
  ["postRecoveryENSupply", "Post-Recovery EN Supply", true, 0],
  ["fullRechargeTime", "Full Recharge Time (s)", false, 2],
  ["dps", "Sustained DPS", true, 1],
  ["directDps", "Direct Hit DPS", true, 1],
  ["impactPerSec", "Impact / s", true, 1],
  ["accImpactPerSec", "Acc. Impact / s (Stagger)", true, 1],
  ["targetTracking", "Target Tracking", true, 1],
  ["fcsAvg", "FCS Avg Assist", true, 1],
];

const state = {
  meta: null,
  saveData: null,
  savePath: null,
  saveMtime: null,
  saveSize: null,
  missionId: null,
  useMissionPreset: true,
  missionSelectionMode: "auto",
  missionProgress: null,
  preset: "pve_auto",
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
  upgradesDirty: true,
  optSeq: 0,
  upgradeSeq: 0,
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

function fmt(val, dec = 0) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: dec,
    maximumFractionDigits: dec,
  });
}

async function fetchJson(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Lỗi HTTP ${res.status}`);
  return data;
}

function saveOsToStorage() {
  try {
    localStorage.setItem("ac6_opt_os", JSON.stringify(state.osTuning));
  } catch {}
}

function loadOsFromStorage() {
  try {
    const raw = localStorage.getItem("ac6_opt_os");
    if (raw) {
      Object.assign(state.osTuning, JSON.parse(raw));
      if (!Array.isArray(state.osTuning.expansions)) state.osTuning.expansions = [];
    }
  } catch {}
}

function syncManualExpansions() {
  if (!state.saveData || state.saveData.is_demo) return;
  const validExp = new Set((state.meta.catalog.Expansion || []).map((p) => p.name));
  const picked = (state.osTuning.expansions || []).filter((n) => validExp.has(n));
  state.saveData.owned.expansion = picked;
  if (state.saveData.owned_counts) state.saveData.owned_counts.expansion = picked.length;
}

function getMissionMeta(missionId) {
  if (!missionId || !state.meta || !Array.isArray(state.meta.missions)) return null;
  return state.meta.missions.find((m) => m.id === missionId) || null;
}

function renderMissionDropdown() {
  const sel = $("missionSelect");
  if (!sel || !state.meta) return;
  sel.innerHTML = `<option value="">— Tự do (Không theo Mission) —</option>`;
  const chapters = state.meta.chapters || [1, 2, 3, 4, 5];
  for (const ch of chapters) {
    const grp = document.createElement("optgroup");
    grp.label = `Chapter ${ch}`;
    const items = (state.meta.missions || []).filter((m) => m.chapter === ch);
    for (const m of items) {
      const opt = document.createElement("option");
      opt.value = m.id;
      const cycleTag = m.ng_cycle && m.ng_cycle !== "NG" ? ` [${m.ng_cycle}]` : "";
      opt.textContent = `${m.code}: ${m.name} (${m.name_vi})${cycleTag}`;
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
    badge.textContent = "Chế độ Tự do";
    badge.className = "mission-badge";
    noteEl.textContent = "Đang dùng Preset và trọng số tự do (không gắn với Mission).";
  } else {
    if (state.missionSelectionMode === "auto" && mp) {
      if (mp.confidence === "high") {
        badge.textContent = "Nhận diện từ Save";
        badge.className = "mission-badge high";
      } else {
        badge.textContent = "Ước lượng theo kho đồ (Tự chọn)";
        badge.className = "mission-badge inferred";
      }
    } else {
      badge.textContent = state.useMissionPreset ? "Đã chọn tay" : "Chọn tay + Preset riêng";
      badge.className = "mission-badge manual";
    }
    noteEl.textContent = (mp && mp.note) || "Chọn một màn để phân tích lối build phù hợp.";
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
  state.upgradesDirty = true;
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
      if (state.missionId) {
        state.useMissionPreset = false;
        state.missionSelectionMode = "manual";
        renderMissionStatus();
      }
      renderPresets();
      renderSliders();
      state.upgradesDirty = true;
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
      state.upgradesDirty = true;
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
        if (state.locked.legs) {
          const legMeta = new Map((state.meta.catalog.Legs || []).map((p) => [p.name, p.legType]));
          if (!state.legTypes.has(legMeta.get(state.locked.legs))) {
            const dropped = state.locked.legs;
            delete state.locked.legs;
            renderLockSelectors();
            showToast(`Đã bỏ khóa chân ${dropped} (khác loại chân đã chọn).`);
          }
        }
      } else {
        state.legTypes.add(lt);
      }
      renderLegTypes();
      state.upgradesDirty = true;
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
      state.upgradesDirty = true;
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
    state.upgradesDirty = true;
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
      state.upgradesDirty = true;
    };
    const txt = document.createElement("span");
    txt.textContent = item.name;
    lbl.append(cb, txt);
    expWrap.appendChild(lbl);
  }
}

function pruneInvalidLocks() {
  for (const [slot, val] of Object.entries({ ...state.locked })) {
    if (!getSlotOptions(slot).includes(val)) delete state.locked[slot];
  }
}

function getSlotOptions(slot) {
  if (!state.saveData) return [];
  const owned = new Set(state.saveData.owned[slot] || []);
  if (state.osTuning.weapon_bay) {
    if (slot === "rightBack") (state.saveData.owned.rightArm || []).forEach((n) => owned.add(n));
    if (slot === "leftBack") (state.saveData.owned.leftArm || []).forEach((n) => owned.add(n));
  }
  const list = Array.from(owned).sort();
  if (["rightArm", "leftArm", "rightBack", "leftBack", "expansion"].includes(slot)) {
    list.push("(NOTHING)");
  } else if (slot === "booster") {
    const legMeta = new Map((state.meta.catalog.Legs || []).map((p) => [p.name, p.legType]));
    const hasTank = (state.saveData.owned.legs || []).some((n) => legMeta.get(n) === "Tank");
    if (hasTank) list.push("(NOTHING)");
  }
  return list;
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
    sel.innerHTML = `<option value="">(Tự động)</option>` + opts.map(
      (n) => `<option value="${escapeHtml(n)}"${n === curLock ? " selected" : ""}>${escapeHtml(n)}</option>`
    ).join("");
    sel.onchange = () => {
      if (sel.value) {
        state.locked[slot] = sel.value;
        if (state.excluded.delete(sel.value)) renderExcludeTags();
        const legMeta = new Map((state.meta.catalog.Legs || []).map((p) => [p.name, p.legType]));
        if (slot === "legs") {
          const lt = legMeta.get(sel.value);
          if (lt === "Tank" && state.locked.booster && state.locked.booster !== "(NOTHING)") {
            delete state.locked.booster;
            renderLockSelectors();
            showToast("Chân Tank không dùng Booster rời — đã tự bỏ khóa Booster.");
          } else if (lt && lt !== "Tank" && state.locked.booster === "(NOTHING)") {
            delete state.locked.booster;
            renderLockSelectors();
            showToast("Chân thường cần Booster — đã tự bỏ khóa (NOTHING).");
          }
        } else if (slot === "booster" && state.locked.legs) {
          const lt = legMeta.get(state.locked.legs);
          if (sel.value === "(NOTHING)" && lt !== "Tank") {
            delete state.locked.legs;
            renderLockSelectors();
            showToast("Khóa Booster = (NOTHING) chỉ hợp lệ với chân Tank — đã bỏ khóa chân.");
          } else if (sel.value !== "(NOTHING)" && lt === "Tank") {
            delete state.locked.legs;
            renderLockSelectors();
            showToast("Khóa Booster rời không dùng với chân Tank — đã bỏ khóa chân.");
          }
        }
      } else {
        delete state.locked[slot];
      }
      sel.className = sel.value ? "locked" : "";
      state.upgradesDirty = true;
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
  state.upgradesDirty = true;
  return removedLock;
}

function renderExcludeTags() {
  const list = $("excludeTags");
  list.innerHTML = "";
  if (state.excluded.size === 0) {
    list.innerHTML = `<span class="hint-text">Chưa loại trừ part nào.</span>`;
    return;
  }
  for (const name of Array.from(state.excluded).sort()) {
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.innerHTML = `${escapeHtml(name)} <button title="Xóa">×</button>`;
    tag.querySelector("button").onclick = () => {
      state.excluded.delete(name);
      renderExcludeTags();
      state.upgradesDirty = true;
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
  state.upgradesDirty = true;

  // Reset leg filter if the newly loaded inventory has no matching legs
  const ownedLegs = data.owned.legs || [];
  const legMeta = new Map((state.meta.catalog.Legs || []).map((p) => [p.name, p.legType]));
  if (ownedLegs.length && !ownedLegs.some((n) => state.legTypes.has(legMeta.get(n)))) {
    state.legTypes = new Set(state.meta.leg_types);
    renderLegTypes();
  }

  const pill = $("saveStatus");
  const count = data.unique_parts_count || 0;
  if (data.is_demo) {
    pill.textContent = `${data.source} • ${count} parts`;
    pill.className = "status-pill warn";
  } else {
    const okTxt = data.md5_ok ? "MD5 OK" : "MD5 cảnh báo";
    pill.textContent = `Save đã đọc (${count} parts • ${okTxt})`;
    pill.className = "status-pill " + (data.md5_ok ? "ok" : "warn");
  }

  $("invCountBadge").textContent = String(count);
  $("osMessage").textContent = data.os_message || "";
  if (data.os_status === "empty") {
    for (const k of Object.keys(OS_LABELS)) state.osTuning[k] = 0;
    state.osTuning.weapon_bay = false;
    state.osTuning.expansions = [];
    saveOsToStorage();
  }
  syncManualExpansions();
  renderOsControls();

  pruneInvalidLocks();
  renderLockSelectors();
  renderInventory();

  state.missionProgress = data.mission_progress || null;
  const recId = state.missionProgress && state.missionProgress.recommended_mission_id;
  if (!isAutoWatch) {
    state.missionSelectionMode = "auto";
    if (recId && getMissionMeta(recId)) {
      selectMission(recId, { mode: "auto", triggerOptimize: false });
    } else {
      renderMissionStatus();
    }
  } else if (state.missionSelectionMode === "auto" && recId && getMissionMeta(recId)) {
    selectMission(recId, { mode: "auto", triggerOptimize: false });
  } else {
    renderMissionStatus();
  }

  if (isAutoWatch) showToast("Phát hiện file save AC60000.sl2 vừa cập nhật — đã tự động tối ưu lại!");
  runOptimize();
}

async function loadLocalSave(path = null, isAutoWatch = false) {
  try {
    const url = path ? `/api/saves/load?path=${encodeURIComponent(path)}` : "/api/saves/load";
    const data = await fetchJson(url);
    $("demoSelect").value = "";
    applySaveData(data, { isAutoWatch });
    return true;
  } catch (err) {
    return false;
  }
}

async function loadDemo(demoId) {
  try {
    const data = await fetchJson(`/api/demo/${encodeURIComponent(demoId)}`);
    applySaveData(data);
  } catch (err) {
    showToast("Lỗi tải demo: " + err.message);
  }
}

async function runOptimize() {
  if (!state.saveData) return;
  const seq = ++state.optSeq;
  const btn = $("btnOptimize");
  btn.disabled = true;
  btn.textContent = "ĐANG TỐI ƯU...";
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
      mission_id: state.missionId,
      use_mission_preset: state.useMissionPreset,
    };
    const res = await fetchJson("/api/optimize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (seq !== state.optSeq) return;
    state.lastResults = res;
    state.selectedRank = 0;
    renderResults();
    if ($("tab-upgrades").classList.contains("active")) {
      loadUpgrades();
    }
  } catch (err) {
    if (seq !== state.optSeq) return;
    $("optimizeError").textContent = "Lỗi tối ưu: " + err.message;
    $("optimizeError").classList.remove("hidden");
  } finally {
    if (seq === state.optSeq) {
      btn.disabled = false;
      btn.textContent = "TỐI ƯU BUILD";
    }
  }
}

function renderAnalysisBlock(analysis, extraTitle = "") {
  if (!analysis) return "";
  const strengths = (analysis.strengths || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("");
  const issues = (analysis.issues || []).map((it) => {
    const cls = it.severity === "error" ? "issue-error" : (it.severity === "warn" ? "issue-warn" : "issue-info");
    const tag = it.severity === "error" ? "Lỗi" : (it.severity === "warn" ? "Lưu ý" : "Gợi ý");
    return `<li class="${cls}"><strong>[${tag}]</strong> ${escapeHtml(it.text)}</li>`;
  }).join("");
  return `
    <div class="analysis-head">
      <span class="analysis-arch">${escapeHtml(extraTitle || "Phân tích build")}: <strong>${escapeHtml(analysis.archetype || "Đa năng")}</strong></span>
    </div>
    <div class="analysis-cols">
      ${strengths ? `<ul class="reasons">${strengths}</ul>` : ""}
      ${issues ? `<ul class="analysis-issues">${issues}</ul>` : `<div class="hint-text" style="color:#a7f3d0">Không phát hiện lỗi lắp ghép hoặc nút thắt synergy.</div>`}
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
    .map((a) => `<span class="arch-pill">${escapeHtml(ARCHETYPE_LABELS[a] || a)}</span>`)
    .join("");

  card.innerHTML = `
    <div class="mission-brief-head">
      <div class="mission-brief-title">
        Chapter ${escapeHtml(mission.chapter)} (${escapeHtml(mission.code)}${escapeHtml(cycleTag)}): ${escapeHtml(mission.name)} — ${escapeHtml(mission.name_vi)}
      </div>
      <div class="mission-meta-badges">
        <span class="mission-chip">${escapeHtml(lenText)}</span>
        ${boss ? `<span class="mission-chip boss">Boss: ${escapeHtml(boss.name)}</span>` : ""}
      </div>
    </div>
    <div class="mission-brief-grid">
      <div class="mission-brief-item"><strong>Kẻ địch:</strong> ${escapeHtml((mission.enemies && mission.enemies.summary) || "")}</div>
      <div class="mission-brief-item"><strong>Địa hình:</strong> ${escapeHtml((mission.terrain && mission.terrain.summary) || "")}</div>
      ${boss ? `<div class="mission-brief-item"><strong>Đặc điểm Boss:</strong> ${escapeHtml(boss.notes || "")}</div>` : ""}
    </div>
    <div class="mission-brief-summary"><strong>Chiến thuật:</strong> ${escapeHtml(mission.tactical_summary || "")}</div>
    ${archHtml ? `<div class="mission-brief-archs"><span>Lối build hợp màn:</span>${archHtml}</div>` : ""}
    ${warnHtml}
  `;
  card.classList.remove("hidden");
}

function renderResults() {
  const res = state.lastResults;
  const list = $("topBuildsList");
  const errBox = $("optimizeError");
  const basePanel = $("baselineAnalysis");
  list.innerHTML = "";

  if (!res || res.error) {
    renderMissionBrief(res ? res.mission : null, res ? res.mission_warnings : []);
    errBox.textContent = (res && res.error) || "Chưa có kết quả.";
    errBox.classList.remove("hidden");
    basePanel.classList.add("hidden");
    $("compareSection").classList.add("hidden");
    return;
  }
  errBox.classList.add("hidden");
  renderMissionBrief(res.mission, res.mission_warnings || []);

  if (res.baseline && res.baseline.analysis) {
    const bst = res.baseline.stats || {};
    const archList = (res.analyzed_archetypes || []).map((a) => `<span class="arch-pill">${escapeHtml(a)}</span>`).join("");
    basePanel.innerHTML = `
      <div class="panel-title">
        <span>Chẩn đoán build hiện tại</span>
        <span class="hint-text">${escapeHtml(bst.legType || "")} • ${escapeHtml(bst.weightClass || "")} (${fmt(bst.totalWeight)})</span>
      </div>
      ${renderAnalysisBlock(res.baseline.analysis, "Lối chơi nhận diện")}
      ${archList ? `<div class="arch-pills"><span>Hướng tối ưu đã quét:</span>${archList}</div>` : ""}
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
        <strong>R:</strong> ${escapeHtml(b.build.rightArm)} / ${escapeHtml(b.build.rightBack)}<br/>
        <strong>L:</strong> ${escapeHtml(b.build.leftArm)} / ${escapeHtml(b.build.leftBack)}
      </div>
      <div class="card-frame">
        ${escapeHtml(st.weightClass || "")} (${fmt(st.totalWeight)})${escapeHtml(hoverNote)}<br/>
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
  const baseBuild = base ? base.build : {};
  const baseStats = base ? base.stats : null;
  const st = chosen.stats;

  $("compareTitle").textContent = `Chi tiết Build #${chosen.rank} (Score ${fmt(chosen.score, 1)})` +
    (base && base.score !== null ? ` vs Build hiện tại (Score ${fmt(base.score, 1)})` : "");

  // 12-slot parts grid
  $("partsDetailGrid").innerHTML = ALL_SLOTS.map((slot) => {
    const name = chosen.build[slot] || "(NOTHING)";
    const prev = baseBuild[slot] || "(NOTHING)";
    const changed = baseStats && name !== prev;
    return `
      <div class="part-slot-box${changed ? " changed" : ""}">
        <div class="part-slot-label">
          <span>${SLOT_LABELS[slot]}</span>
          ${changed ? `<span style="color:var(--accent)">MỚI</span>` : ""}
        </div>
        <div class="part-slot-name">${escapeHtml(name)}</div>
        ${changed ? `<div class="part-slot-prev">Hiện tại: ${escapeHtml(prev)}</div>` : ""}
      </div>
    `;
  }).join("");

  // Load limit bars
  const mkBar = (label, cur, limit) => {
    const pct = limit > 0 ? Math.min(100, (cur / limit) * 100) : 0;
    const cls = cur > limit ? "over" : (pct > 92 ? "warn" : "");
    return `
      <div class="load-bar-box">
        <div class="load-bar-top">
          <span>${label}</span>
          <strong>${fmt(cur)} / ${fmt(limit)} (${fmt(pct, 0)}%)</strong>
        </div>
        <div class="bar-track"><div class="bar-fill ${cls}" style="width:${pct}%"></div></div>
      </div>
    `;
  };
  $("loadBars").innerHTML =
    mkBar("Arms Load", st.totalArmsLoad, st.armsLoadLimit) +
    mkBar("Legs Load", st.totalLoad, st.loadLimit) +
    mkBar("EN Load / Output", st.enLoad, st.enOutput);

  const cmpAn = $("compareAnalysis");
  if (chosen.analysis) {
    const hoverLine = st.hoverSpeed ? ` • Tetrapod Hover: ${fmt(st.hoverSpeed, 1)} / Hover QB: ${fmt(st.hoverQBSpeed, 1)}` : "";
    cmpAn.innerHTML = renderAnalysisBlock(chosen.analysis, `Phân tích Build #${chosen.rank}${hoverLine}`);
    cmpAn.classList.remove("hidden");
  } else {
    cmpAn.classList.add("hidden");
  }

  // Comparison table
  const rows = STAT_ROWS.map(([key, label, higherBetter, dec]) => {
    const newVal = st[key];
    const oldVal = baseStats ? baseStats[key] : null;
    let deltaHtml = "<td>—</td>";
    if (oldVal !== null && oldVal !== undefined) {
      const diff = newVal - oldVal;
      if (Math.abs(diff) < (dec === 0 ? 0.5 : 0.01)) {
        deltaHtml = `<td class="num">0</td>`;
      } else {
        const isGood = higherBetter ? diff > 0 : diff < 0;
        const sign = diff > 0 ? "+" : "";
        deltaHtml = `<td class="num ${isGood ? "good" : "bad"}">${sign}${fmt(diff, dec)}</td>`;
      }
    }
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
          <th>Chỉ số</th>
          <th style="text-align:right">Hiện tại</th>
          <th style="text-align:right">Build #${chosen.rank}</th>
          <th style="text-align:right">Chênh lệch</th>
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
  wrap.innerHTML = `<p class="empty-msg">Đang phân tích các parts nâng cấp đáng mua...</p>`;
  $("dreamBuildPanel").classList.add("hidden");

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
        mission_id: state.missionId,
        use_mission_preset: state.useMissionPreset,
      }),
    });
    if (seq !== state.upgradeSeq) return;
    state.upgradesDirty = false;
    const mPrefix = res.mission ? `[Đang phân tích cho màn ${res.mission.name}] ` : "";
    $("upgradeNote").textContent = mPrefix + (res.note || "");

    if (res.error) {
      wrap.innerHTML = `<div class="alert alert-warn">${escapeHtml(res.error)}</div>`;
      return;
    }

    const warnHtml = (res.mission_warnings || [])
      .map((w) => `<div class="alert alert-warn">${escapeHtml(w)}</div>`)
      .join("");

    if (!res.single_upgrades || res.single_upgrades.length === 0) {
      wrap.innerHTML = warnHtml + `<p class="empty-msg">Kho parts hiện tại đã tối ưu rất tốt cho preset này (không có món đơn lẻ nào tăng điểm đáng kể khi thay 1 slot).</p>`;
    } else {
      const rows = res.single_upgrades.map((u) => `
        <tr>
          <td>${SLOT_LABELS[u.slot] || u.slot}</td>
          <td><strong>${escapeHtml(u.part)}</strong><div class="hint-text" style="margin:0">${escapeHtml(u.description || u.manufacturer)}</div></td>
          <td>${escapeHtml(u.replaces || "—")}</td>
          <td class="num good">+${fmt(u.score_delta, 2)}</td>
          <td class="num ${u.delta_ap >= 0 ? "good" : "bad"}">${u.delta_ap >= 0 ? "+" : ""}${fmt(u.delta_ap)}</td>
          <td class="num ${u.delta_speed >= 0 ? "good" : "bad"}">${u.delta_speed >= 0 ? "+" : ""}${fmt(u.delta_speed, 1)}</td>
          <td class="num ${u.delta_dps >= 0 ? "good" : "bad"}">${u.delta_dps >= 0 ? "+" : ""}${fmt(u.delta_dps, 1)}</td>
          <td class="num ${u.delta_stagger >= 0 ? "good" : "bad"}">${u.delta_stagger >= 0 ? "+" : ""}${fmt(u.delta_stagger, 1)}</td>
          <td class="num ${u.delta_en >= 0 ? "good" : "bad"}">${u.delta_en >= 0 ? "+" : ""}${fmt(u.delta_en)}</td>
        </tr>
      `).join("");
      wrap.innerHTML = warnHtml + `
        <table>
          <thead>
            <tr>
              <th>Slot</th>
              <th>Part gợi ý mua</th>
              <th>Thay cho</th>
              <th style="text-align:right">Điểm</th>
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

    if (res.dream_build) {
      const db = res.dream_build;
      const missing = db.missing_parts || [];
      $("dreamBuildPanel").classList.remove("hidden");
      $("dreamBuildContent").innerHTML = `
        <p class="hint-text" style="margin-bottom:8px">
          Score mục tiêu: <strong style="color:var(--accent)">${fmt(db.score, 1)}</strong>
          (vs hiện tại tốt nhất: <strong>${fmt(res.owned_best.score, 1)}</strong>) •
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
        ${missing.length ? `<div><strong style="font-size:12px">Các part còn thiếu (${missing.length}):</strong><br/>${missing.map((m) => `<span class="missing-chip">${SLOT_LABELS[m.slot]}: ${escapeHtml(m.part)}</span>`).join("")}</div>` : `<p class="hint-text" style="color:var(--good)">Bạn đã sở hữu toàn bộ parts của Dream Build này!</p>`}
      `;
    }
  } catch (err) {
    if (seq !== state.upgradeSeq) return;
    wrap.innerHTML = `<div class="alert alert-warn">Lỗi phân tích nâng cấp: ${escapeHtml(err.message)}</div>`;
  }
}

function renderInventory() {
  if (!state.saveData) return;
  const q = ($("invFilter").value || "").trim().toLowerCase();
  const eq = state.saveData.equipped || {};
  $("invMetaText").textContent =
    `Nguồn: ${state.saveData.source} • Tổng ${state.saveData.unique_parts_count} parts không trùng (tách riêng tay Phải/Trái).`;

  const grid = $("inventoryGrid");
  grid.innerHTML = "";
  for (const slot of ALL_SLOTS) {
    const items = (state.saveData.owned[slot] || []).filter((n) => !q || n.toLowerCase().includes(q));
    if (q && items.length === 0) continue;
    const cat = document.createElement("div");
    cat.className = "inv-cat";
    cat.innerHTML = `<h3>${SLOT_LABELS[slot]} (${items.length})</h3>`;
    if (items.length === 0) {
      cat.innerHTML += `<div class="hint-text">${slot === "expansion" ? "Expansion được mở qua OS Tuning (bật trong mục OS Tuning bên trái)" : "Chưa có part"}</div>`;
    } else {
      for (const name of items) {
        const isEq = eq[slot] === name;
        const row = document.createElement("div");
        row.className = "inv-item" + (isEq ? " equipped" : "");
        row.innerHTML = `
          <span>${escapeHtml(name)}${isEq ? " ★" : ""}</span>
          <span class="inv-actions">
            <button class="inv-btn" data-act="lock" title="Khóa part này">Khóa</button>
            <button class="inv-btn" data-act="exc" title="Loại trừ part này">Loại</button>
          </span>
        `;
        row.querySelector('[data-act="lock"]').onclick = () => {
          state.locked[slot] = name;
          if (state.excluded.delete(name)) renderExcludeTags();
          renderLockSelectors();
          state.upgradesDirty = true;
          showToast(`Đã khóa ${SLOT_LABELS[slot]}: ${name}`);
        };
        row.querySelector('[data-act="exc"]').onclick = () => {
          const unlocked = excludePart(name);
          showToast(unlocked ? `Đã loại trừ (và bỏ khóa): ${name}` : `Đã loại trừ: ${name}`);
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

function startSaveWatcher() {
  let checking = false;
  setInterval(async () => {
    if (document.hidden || checking || !$("watchSave").checked || !state.savePath) return;
    checking = true;
    try {
      const info = await fetchJson(`/api/saves/check?path=${encodeURIComponent(state.savePath)}`);
      if (info.exists && (info.mtime !== state.saveMtime || info.size !== state.saveSize)) {
        await loadLocalSave(state.savePath, true);
      }
    } catch {} finally {
      checking = false;
    }
  }, 6000);
}

async function init() {
  loadOsFromStorage();
  state.meta = await fetchJson("/api/meta");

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
  $("missionSelect").onchange = (e) => selectMission(e.target.value || null, { mode: "manual", triggerOptimize: true });
  $("btnUseSaveMission").onclick = () => {
    const recId = state.missionProgress && state.missionProgress.recommended_mission_id;
    if (recId) selectMission(recId, { mode: "auto", triggerOptimize: true });
  };
  $("btnOptimize").onclick = () => runOptimize();
  $("btnRefreshUpgrades").onclick = () => loadUpgrades();
  $("btnAutoLoad").onclick = async () => {
    const ok = await loadLocalSave();
    showToast(ok ? "Đã đọc lại file AC60000.sl2!" : "Không tìm thấy AC60000.sl2 mặc định trên máy.");
  };
  $("btnClearLocks").onclick = () => {
    state.locked = {};
    renderLockSelectors();
    state.upgradesDirty = true;
  };
  $("btnClearExcludes").onclick = () => {
    state.excluded.clear();
    renderExcludeTags();
    state.upgradesDirty = true;
  };
  $("btnAddExclude").onclick = () => {
    const v = $("excludeSearch").value.trim();
    if (!v) return;
    excludePart(v);
    $("excludeSearch").value = "";
  };
  $("excludeSearch").onkeydown = (e) => {
    if (e.key === "Enter") $("btnAddExclude").click();
  };
  $("invFilter").oninput = () => renderInventory();

  $("fileUpload").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const data = await fetchJson("/api/saves/upload", { method: "POST", body: fd });
      $("demoSelect").value = "";
      applySaveData(data);
      showToast(`Đã đọc ${file.name} thành công!`);
    } catch (err) {
      showToast("Lỗi đọc file save: " + err.message, 4500);
    } finally {
      e.target.value = "";
    }
  };

  // Auto-load local Steam save, fallback to Demo Chapter 1
  const loaded = await loadLocalSave();
  if (!loaded) {
    $("demoSelect").value = "chapter1";
    await loadDemo("chapter1");
    showToast("Không tìm thấy file save Steam — đang mở chế độ Demo.");
  }
  startSaveWatcher();
}

init().catch((err) => {
  $("saveStatus").textContent = "Lỗi khởi tạo: " + err.message;
  $("saveStatus").className = "status-pill warn";
});

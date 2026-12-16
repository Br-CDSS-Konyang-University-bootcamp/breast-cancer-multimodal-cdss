// 화면 껍데기: 위 막대(단계 묶음), 환자 고르기, 사이드바(묶음별 모듈 · 상태 표시), 경로 줄, 모듈 화면 열기.
// 모양은 design/ 시안(console) 뼈대를 따릅니다 (design/README.md 4절 · 12절).
// 모듈 화면 자체는 web/modules/<id>/ (panel.html · panel.css · panel.js)에서 담당자가 따로 만듭니다.
import { api } from "./api.js";
import * as ui from "./ui.js";

const $ = (selector) => document.querySelector(selector);
const state = { patients: [], patient: null, modules: [], done: new Set(), openId: null, unmount: null };

// 사이드바 묶음: 모듈 종류(kind) → 시안의 "판독 · 처방 · 리포트". 리포트는 묶음 없이 한 줄.
// 판독은 수술 전 · 수술 후로 나눈다: 모듈 stage가 S1~S3(진단 · 생검 · 치료 계획)이면 수술 전, 그 밖(수술 후 병리, 단계 없음)은 수술 후
const PRE_SURGERY = new Set(["S1", "S2", "S3"]);
const PREDICT_ICON = '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5"/>';
const GROUPS = [
  { key: "predict-pre", kind: "predict", title: "판독 - 수술 전", icon: PREDICT_ICON, match: (m) => PRE_SURGERY.has(m.stage) },
  { key: "predict-post", kind: "predict", title: "판독 - 수술 후", icon: PREDICT_ICON, match: (m) => !PRE_SURGERY.has(m.stage) },
  { key: "recommend", kind: "recommend", title: "처방", icon: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>' },
  { key: "report", kind: "report", title: "리포트", icon: '<path d="M6 3h9l3 3v15H6z"/><path d="M9 12h6M9 16h6"/>', solo: true },
];
const groupOf = (m) => GROUPS.find((g) => g.kind === m.kind && (!g.match || g.match(m))) || GROUPS[0];

function icon(paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = paths;
  return svg;
}

async function init() {
  try {
    state.patients = await api.patients();
  } catch (err) {
    ui.renderError($("#workspace"), err);
    return;
  }
  const select = $("#patient-select");
  const search = $("#patient-search");
  select.addEventListener("change", () => {
    // 고른 뒤에는 찾기 칸을 비워 전체 명단으로 되돌린다
    search.value = "";
    selectPatient(select.value).then(() => fillPatients(""));
  });
  search.addEventListener("input", () => fillPatients(search.value));
  if (state.patients.length) state.patient = state.patients[0];
  fillPatients("");
  if (state.patient) await selectPatient(state.patient.id);
}

const patientLabel = (p) => `${p.id} · ${p.source} · ${p.subtype}`;

// 찾기 칸에 맞는 환자만 목록에 둔다 (지금 환자는 안 맞아도 맨 위에 남김)
function fillPatients(query) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = state.patients.filter((p) => words.every((w) => patientLabel(p).toLowerCase().includes(w)));
  if (state.patient && !shown.includes(state.patient)) shown.unshift(state.patient);
  const select = $("#patient-select");
  select.replaceChildren(...shown.map((p) => ui.el("option", { value: p.id }, patientLabel(p))));
  if (state.patient) select.value = state.patient.id;
  const search = $("#patient-search");
  search.placeholder = `환자 찾기 (전체 ${state.patients.length}명)`;
  search.title = `${shown.length}명 / 전체 ${state.patients.length}명 · ID · 출처 · 아형으로 찾기`;
}

async function selectPatient(patientId) {
  state.patient = state.patients.find((p) => p.id === patientId);
  renderPatientBar();
  try {
    state.modules = await api.modules(patientId);
  } catch (err) {
    ui.renderError($("#workspace"), err);
    return;
  }
  await loadDone(patientId);
  renderNav();
  // 보던 모듈이 이 환자에게도 열리면 그대로 다시 연다
  const open = state.modules.find((m) => m.id === state.openId);
  if (open && !open.disabled_reason) await openModule(open.id);
  else showEmpty();
}

function renderPatientBar() {
  const p = state.patient;
  // 빈 값("—" 또는 없음)은 빼고 이어 붙임
  $("#patient-name").textContent = [p.id, p.age != null ? `${p.age}세` : null, p.histology, p.subtype]
    .filter((v) => v && v !== "—").join(" · ");
  $("#patient-stage").replaceChildren(ui.el("span", { class: "shell-tag" }, "현재 치료 단계"), `${p.stage_label} 진행`);
}

// 이 환자로 이미 실행한 모듈 (사이드바 오른쪽 "결과" 표시). 못 읽어도 화면은 그대로 쓴다
async function loadDone(patientId) {
  try {
    state.done = new Set(Object.keys(await api.results(patientId)));
  } catch (err) {
    console.error(err);
    state.done = new Set();
  }
}

function renderCrumb() {
  const m = state.modules.find((x) => x.id === state.openId);
  // 모듈을 고르기 전(첫 화면)에는 경로 대신 실행 순서 안내만 보인다
  $("#crumb").classList.toggle("is-guide", !m);
  if (m) $("#crumb-path").textContent = groupOf(m).solo ? m.title : `${groupOf(m).title} › ${m.title}`;
  else $("#crumb-path").replaceChildren(ui.el("span", { class: "shell-tag" }, "실행 순서"), "환자 선택 › 모듈 선택");
}

function navBadge(m) {
  if (m.disabled_reason) return ui.el("span", { class: "shell-nav-badge is-off" }, "꺼짐");
  if (state.done.has(m.id)) return ui.el("span", { class: "shell-nav-badge is-done" }, "결과");
  return ui.el("span", { class: "shell-nav-badge is-todo" }, "실행 전");
}

function navItem(m, label, solo) {
  return ui.el("button", {
    class: `shell-nav-item kind-${m.kind}${solo ? " is-solo" : ""}`,
    type: "button",
    "data-id": m.id,
    disabled: Boolean(m.disabled_reason),
    title: m.disabled_reason || null,
    onclick: () => openModule(m.id),
  },
  solo && icon(groupOf(m).icon),
  ui.el("span", { class: "shell-nav-num" }, label),
  ui.el("span", { class: "shell-nav-text" },
    ui.el("span", { class: "shell-nav-title" }, m.title),
    m.disabled_reason && ui.el("span", { class: "shell-nav-sub" }, m.disabled_reason)),
  navBadge(m));
}

function renderNav() {
  // 번호는 서버 순서(치료 순서) 그대로: 1, 2, 3 … , 리포트는 R
  let number = 0;
  const labels = new Map(state.modules.map((m) => [m.id, m.kind === "report" ? "R" : String(++number)]));
  const nodes = [];
  for (const g of GROUPS) {
    const mods = state.modules.filter((m) => groupOf(m) === g);
    if (!mods.length) continue;
    if (g.solo) {
      nodes.push(...mods.map((m) => navItem(m, labels.get(m.id), true)));
      continue;
    }
    nodes.push(ui.el("div", { class: "shell-nav-group", "data-kind": g.kind, "data-group": g.key }, icon(g.icon), g.title),
      ui.el("div", { class: "shell-nav-subs" }, mods.map((m) => navItem(m, labels.get(m.id), false))));
  }
  $("#module-nav").replaceChildren(...nodes);

  // 위 막대: 묶음마다 버튼 하나. 누르면 그 묶음의 첫 번째 켜진 모듈을 연다
  $("#group-nav").replaceChildren(...GROUPS.filter((g) => state.modules.some((m) => groupOf(m) === g)).map((g) => {
    const first = state.modules.find((m) => groupOf(m) === g && !m.disabled_reason);
    return ui.el("button", {
      type: "button",
      "data-kind": g.kind,
      "data-group": g.key,
      disabled: !first,
      title: first ? null : "이 환자에게 켜진 모듈 없음",
      onclick: () => first && openModule(first.id),
    }, g.title);
  }));
  markActive();
}

function markActive() {
  for (const btn of document.querySelectorAll(".shell-nav-item")) {
    if (btn.dataset.id === state.openId) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }
  const open = state.modules.find((m) => m.id === state.openId);
  const key = open ? groupOf(open).key : null;
  for (const node of document.querySelectorAll(".shell-nav-group")) node.classList.toggle("is-open", node.dataset.group === key);
  for (const btn of document.querySelectorAll("#group-nav button")) {
    if (btn.dataset.group === key) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }
  renderCrumb();
}

function showEmpty() {
  closeCurrent();
  state.openId = null;
  markActive();
  $("#workspace").replaceChildren(ui.el("div", { class: "shell-empty" }, "왼쪽에서 모듈을 고르세요"));
}

function closeCurrent() {
  if (state.unmount) {
    try { state.unmount(); } catch (err) { console.error(err); }
  }
  state.unmount = null;
}

function loadCss(moduleId) {
  if (document.getElementById(`css-${moduleId}`)) return;
  document.head.append(ui.el("link", { id: `css-${moduleId}`, rel: "stylesheet", href: `modules/${moduleId}/panel.css` }));
}

async function openModule(moduleId) {
  closeCurrent();
  state.openId = moduleId;
  markActive();
  const module = state.modules.find((m) => m.id === moduleId);
  const patient = state.patient;
  // 모듈 화면은 항상 data-module="<id>" 상자 안에 그린다 → panel.css가 이 상자 밖으로 새지 않음
  const root = ui.el("div", { class: "shell-module", "data-module": moduleId });
  $("#workspace").replaceChildren(root);
  try {
    loadCss(moduleId);
    const res = await fetch(`modules/${moduleId}/panel.html`);
    if (!res.ok) throw new Error(`${moduleId}/panel.html을 열 수 없음 (HTTP ${res.status})`);
    root.innerHTML = await res.text();
    const panel = await import(`../modules/${moduleId}/panel.js`);
    const ctx = {
      patient,
      module,
      ui,
      run: async (inputs) => {
        const result = await api.run(moduleId, patient.id, inputs);
        if (state.patient === patient && !state.done.has(moduleId)) {   // 사이드바 "결과" 표시를 바로 바꾼다
          state.done.add(moduleId);
          const badge = document.querySelector(`.shell-nav-item[data-id="${moduleId}"] .shell-nav-badge`);
          if (badge) { badge.className = "shell-nav-badge is-done"; badge.textContent = "결과"; }
        }
        return result;
      },
      results: () => api.results(patient.id),
      upload: (file, onProgress) => api.upload(patient.id, file, onProgress),
    };
    const cleanup = await panel.mount(root, ctx);
    if (state.openId === moduleId && typeof cleanup === "function") state.unmount = cleanup;
  } catch (err) {
    ui.renderError(root, err);
  }
}

init();

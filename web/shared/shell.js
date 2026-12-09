// 화면 껍데기: 환자 고르기, 사이드바, 환자 바, 모듈 화면 열기.
// 모듈 화면 자체는 web/modules/<id>/ (panel.html · panel.css · panel.js)에서 담당자가 따로 만듭니다.
import { api } from "./api.js";
import * as ui from "./ui.js";

const $ = (selector) => document.querySelector(selector);
const state = { patients: [], patient: null, modules: [], openId: null, unmount: null };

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
  renderNav();
  // 보던 모듈이 이 환자에게도 열리면 그대로 다시 연다
  const open = state.modules.find((m) => m.id === state.openId);
  if (open && !open.disabled_reason) await openModule(open.id);
  else showEmpty();
}

function renderPatientBar() {
  const p = state.patient;
  $("#patient-name").textContent = `${p.id} (가상 환자 · ${p.source}) · ${p.age}세 · ${p.histology} · ${p.subtype}`;
  $("#patient-stage").textContent = `현재 단계 ${p.stage} ${p.stage_label}`;
}

function renderNav() {
  let number = 0;
  const items = state.modules.map((m) => {
    const label = m.kind === "report" ? "R" : String(++number);
    const sub = m.disabled_reason || (m.stage ? `쓰는 단계 ${m.stage}` : null);
    return ui.el("button", {
      class: `shell-nav-item kind-${m.kind}`,
      type: "button",
      "data-id": m.id,
      disabled: Boolean(m.disabled_reason),
      title: m.disabled_reason || null,
      onclick: () => openModule(m.id),
    },
    ui.el("span", { class: "shell-nav-num" }, label),
    ui.el("span", { class: "shell-nav-text" },
      ui.el("span", { class: "shell-nav-title" }, m.title),
      sub && ui.el("span", { class: "shell-nav-sub" }, sub)));
  });
  $("#module-nav").replaceChildren(...items);
  markActive();
}

function markActive() {
  for (const btn of document.querySelectorAll(".shell-nav-item")) {
    if (btn.dataset.id === state.openId) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }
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
      run: (inputs) => api.run(moduleId, patient.id, inputs),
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

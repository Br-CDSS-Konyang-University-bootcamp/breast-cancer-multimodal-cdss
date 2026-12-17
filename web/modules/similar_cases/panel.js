// 병리적 유사 환자 조회 화면 (담당 D). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// 결과 data는 modules/similar_cases/schemas/similar_patients.schema.json 형식입니다.
// 배치: 핵심 결과(누가 비슷한가 · 받은 약 · 재발)를 먼저, 전체 치료 현황 · 추적 경과는 아래 참고 자료로 (2026-12-17 팀 피드백).
// 시안의 H&E 비교 그림 · 유사도 점수는 결과에 그림이 없거나 사진 없이 찾았을 때는 만들지 않습니다 (값을 지어내지 않음).
const FILTER_WORDS = { subtype: "아형", pt_group: "pT", pn_group: "pN" };
const GROUPS = {   // 받은 치료로 나눈 군: 이름 · 시안 색 class
  chemo_hormone: ["항암+내분비", "st-hi"],
  hormone: ["내분비 단독", "st-in"],
  her2: ["HER2 표적 포함", "st-hi"],
  chemo: ["항암 단독", "st-in"],
  none: ["보조요법 기록 없음", "st-off"],
};

function groupOf(t) {
  if (t.her2_targeted) return "her2";
  if (t.chemo && t.hormone) return "chemo_hormone";
  if (t.hormone) return "hormone";
  if (t.chemo) return "chemo";
  return "none";
}

const pct = (n, total) => (total ? Math.round((100 * n) / total) : 0);

function card(el, { title, sub, id, wide }, ...body) {
  return el("section", { class: `ui-card${wide ? " sc-wide" : ""}`, id },
    el("div", { class: "sc-ch" }, el("h3", { class: "ui-section-title" }, title), sub && el("span", { class: "sc-sub" }, sub)),
    ...body);
}

const src = (el, ...items) => el("div", { class: "sc-src" }, items.filter(Boolean).map((x) => el("span", {}, x)));

// 참고 자료 1. 받은 치료: 가장 비슷한 n명 비율(막대) vs 같은 조건 전체 비율(세로 선)
function treatmentCard(ui, d) {
  const { el } = ui;
  const s = d.summary;
  const p = d.pool_summary;
  const rows = [["항암", "chemo"], ["내분비", "hormone"], ["HER2 표적", "her2_targeted"], ["방사선", "radiation"], ["재발", "recurrence"]];
  const q = d.query;
  const same = q.filters_used.map((f) => `${FILTER_WORDS[f] || f} ${q[f]}`).join(" · ");
  return card(el, { title: "전체 치료 현황", sub: `비슷한 ${s.neighbors}명 vs 같은 조건 ${p.patients}명`, id: "sc-ref", wide: true },
    el("p", { class: "sc-explain" }, `같은 조건 = ${same}이 이 환자와 같은 TCGA 환자 ${p.patients}명. 막대는 비슷한 ${s.neighbors}명 중 비율, 검은 선은 같은 조건 전체 비율입니다.`),
    el("div", { class: "sc-feats" }, rows.map(([label, key]) =>
      el("div", { class: "sc-fb" },
        el("span", {}, label),
        el("i", {}, el("em", { style: `width:${pct(s[key], s.neighbors)}%` }), el("u", { style: `left:${pct(p[key], p.patients)}%` })),
        el("b", { class: "num" }, `${s[key] ?? 0}/${s.neighbors}`)))),
    el("div", { class: "sc-lg" }, el("span", {}, el("i", { class: "a" }), `비슷한 ${s.neighbors}명`), el("span", {}, el("i", { class: "b" }), `같은 조건 ${p.patients}명 비율`)),
    src(el, "진단 후 1년 안 보조요법 기록", "TCGA-BRCA (GDC)", d.group && `같은 임상 군 (${d.group.name}): ${d.group.patients}명 중 재발 ${d.group.recurrence}명`));
}

// ── 그림 도구: 약 계열 색 · 치료 타임라인 (결과의 treatment.timeline, 진단일부터 날짜) ──
const DRUG_GROUP = { chemo: "항암", hormone: "내분비", her2: "HER2 표적", other: "기타 약" };
const YEAR = 365.25;
const NS = "http://www.w3.org/2000/svg";
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function svgEl(viewW, viewH, label, cls) {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", `0 0 ${viewW} ${viewH}`);
  s.setAttribute("class", cls);
  s.setAttribute("role", "img");
  s.setAttribute("aria-label", label);
  return s;
}

// 약 이름 → 계열: timeline이 있으면 그 값 (TCGA 치료 종류), 없으면 모름
function groupMap(neighbors) {
  const m = new Map();
  for (const n of neighbors) for (const x of n.treatment.timeline || []) m.set(x.drug, x.group);
  return m;
}

// 받은 약 문자열에서 약 이름만 (한 사람에 한 번씩).
// "A + B (날짜 없음: C, D)"의 괄호 앞도 끊어야 함 (12/17 검수: 예전엔 "B  C"를 한 약으로 셌음)
function drugsOf(text) {
  if (!text || text === "기록 없음") return [];
  return [...new Set(text.split(/\s+[→+]\s+|,\s*|\s*\(날짜 없음:\s*|[()]/).map((x) => x.trim()).filter(Boolean))];
}

// 한 사람의 약 막대 (위아래로 약마다 한 줄). 끝 날짜가 없으면 추적 끝까지 옅게
function miniTimeline(n, maxY) {
  const tl = (n.treatment.timeline || []).filter((x) => x.start_day != null);
  const fu = n.outcome.followup_years;
  const W = 300, L = 4, R = 6, lane = 11, top = 4;
  const rows = tl.slice(0, 7);
  const H = top + Math.max(rows.length, 1) * lane + 18;
  const x = (y) => L + ((W - L - R) * Math.min(y, maxY)) / maxY;
  const s = svgEl(W, H, `${n.rank}위 환자의 약 타임라인`, "sc-mini");
  const p = [];
  for (let yr = 0; yr <= maxY; yr += 1)
    p.push(`<line class="grid" x1="${x(yr)}" x2="${x(yr)}" y1="${top}" y2="${H - 14}"/><text class="tick" x="${x(yr)}" y="${H - 3}" text-anchor="middle">${yr}년</text>`);
  if (!rows.length) p.push(`<text class="tick" x="${L + 2}" y="${top + 9}">날짜 있는 약 기록 없음</text>`);
  rows.forEach((d, i) => {
    const y = top + i * lane + 2;
    const a = d.start_day / YEAR;
    const open = d.end_day == null;
    const b = open ? (fu ?? a + 0.1) : d.end_day / YEAR;
    p.push(`<rect class="g-${d.group}${open ? " open" : ""}" x="${x(a)}" y="${y}" width="${Math.max(3, x(b) - x(a))}" height="${lane - 4}" rx="2"><title>${esc(d.drug)} · ${DRUG_GROUP[d.group]} · ${Math.round(d.start_day)}일~${open ? "기록 없음" : Math.round(d.end_day) + "일"}</title></rect>`);
  });
  if (fu != null) {
    const ex = x(fu);
    p.push(n.outcome.recurrence
      ? `<line class="rec" x1="${ex}" x2="${ex}" y1="${top - 2}" y2="${H - 14}"/><text class="rect" x="${ex > W - 40 ? ex - 3 : ex + 3}" y="${top + (rows.length ? 7 : 20)}" text-anchor="${ex > W - 40 ? "end" : "start"}">재발</text>`
      : `<line class="end" x1="${ex}" x2="${ex}" y1="${top - 2}" y2="${H - 14}"/>`);
  }
  s.innerHTML = p.join("");
  return s;
}

// 순위 옆 환자 번호: 가상 병원 번호(VH-T…), 대응표에 없으면 TCGA 바코드
const idOf = (n) => n.vh_ref || n.patient_ref;
// 나이 · 병기: "67세 T2 N1a" (결과 값 그대로)
function shortName(n) {
  const c = n.clinical;
  return [c.age != null ? `${c.age}세` : null, c.pt, c.pn].filter(Boolean).join(" ");
}

// 10명 한눈에: 사람 모양 (빨강 = 재발), 위 3명은 굵은 테두리
function peopleSvg(neighbors) {
  const per = 5, cols = Math.min(per, neighbors.length), W = 84 * cols, H = 96 * Math.ceil(neighbors.length / per);   // 5명씩 두 줄
  const s = svgEl(W, H, `비슷한 환자 ${neighbors.length}명 중 재발 ${neighbors.filter((n) => n.outcome.recurrence).length}명`, "sc-people");
  s.innerHTML = neighbors.map((n, i) => {
    const cx = 42 + (i % per) * 84, oy = Math.floor(i / per) * 96, c = n.outcome.recurrence ? "rec" : "ok", top = n.rank <= 3 ? " top" : "";
    return `<g class="p ${c}${top}" transform="translate(0 ${oy})"><circle cx="${cx}" cy="18" r="11"/><path d="M${cx - 17} 56 q0 -24 17 -24 q17 0 17 24 z"/>` +
      `<text x="${cx}" y="71" text-anchor="middle">${n.rank}위</text><text class="nm" x="${cx}" y="86" text-anchor="middle">${esc(idOf(n))}</text>` +
      `<title>${n.rank}위 · ${esc(idOf(n))} · ${esc(shortName(n))} · ${n.outcome.recurrence ? "재발" : "재발 없음"}</title></g>`;
  }).join("");
  return s;
}

// 한눈에 보기 카드: 사람 그림 · 재발 수 · 많이 받은 약
function glanceCard(ui, d) {
  const { el } = ui;
  const ns = d.neighbors;
  if (!ns.length) return null;
  const rec = ns.filter((n) => n.outcome.recurrence).length;
  const gm = groupMap(ns);
  const count = new Map();
  for (const n of ns) for (const g of drugsOf(n.treatment.adjuvant)) count.set(g, (count.get(g) || 0) + 1);
  const top = [...count.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 6);
  const p = d.pool_summary;
  return el("section", { class: "ui-card sc-wide sc-glance" },
    el("div", { class: "sc-gl-people" }, peopleSvg(ns),
      el("div", { class: "sc-lg" }, el("span", {}, el("i", { class: "ok" }), "재발 없음"), el("span", {}, el("i", { class: "d" }), "재발"), el("span", {}, el("i", { class: "top" }), "가장 비슷한 3명"))),
    el("div", { class: "sc-gl-stat" },
      el("div", { class: "sc-big" }, el("b", { class: "num" }, rec), el("span", { class: "num" }, ` / ${ns.length}명`)),
      el("p", {}, "비슷한 환자 중 재발"),
      p && el("p", { class: "sc-small" }, `같은 조건 전체: ${p.patients}명 중 ${p.recurrence}명`)),
    el("div", { class: "sc-gl-drugs" },
      el("h4", {}, `${ns.length}명이 많이 받은 약`),
      top.length ? top.map(([name, c]) => el("div", { class: "sc-dbar" },
        el("span", { class: "nm" }, name),
        el("i", {}, el("em", { class: `g-${gm.get(name) || "none"}`, style: `width:${(100 * c) / ns.length}%` })),
        el("b", { class: "num" }, `${c}명`))) : el("p", { class: "sc-none" }, "약 기록 없음"),
      el("div", { class: "sc-lg" }, Object.entries(DRUG_GROUP).map(([k, v]) => el("span", {}, el("i", { class: `g-${k}` }), v)))));
}

// ── 핵심 결과: 1) 누가 비슷한가 2) 어떤 약을 받았나 3) 결과(재발)는 어땠나 ──

// 받은 약 문자열("A + B → C")을 단계별 약 칩으로. 약 이름은 결과 그대로 (지어내지 않음)
function drugFlow(el, text) {
  if (!text || text === "기록 없음") return el("span", { class: "sc-none" }, "기록 없음");
  const steps = text.split(" → ");
  const out = [];
  steps.forEach((step, i) => {
    if (i) out.push(el("span", { class: "sc-arrow", "aria-hidden": "true" }, "→"));
    out.push(el("span", { class: `sc-drug${step.startsWith("(") ? " unsure" : ""}` }, step));
  });
  return el("span", { class: "sc-flow" }, out);
}

function outcomeBadge(el, o) {
  const y = o.followup_years;
  if (o.recurrence) return el("span", { class: "sc-st st-up" }, y == null ? "재발" : `${y}년에 재발`);
  return el("span", { class: "sc-st st-ok" }, y == null ? "재발 없음" : `재발 없음 · ${y}년 추적`);
}

// 환자 한 명: 누구 → 받은 약 → 결과
function patientBlock(el, n, { compact, maxY } = {}) {
  const c = n.clinical;
  const t = n.treatment;
  const who = c.histology || "";
  return el("article", { class: `sc-pt${n.outcome.recurrence ? " rec" : ""}${compact ? " compact" : ""}` },
    el("header", {},
      el("span", { class: "sc-rank" }, `${n.rank}위`),
      el("b", { class: "sc-nm" }, idOf(n)),
      el("span", { class: "sc-nm2" }, shortName(n)),
      n.similarity != null && el("span", { class: "sc-simv num" }, `유사도 ${n.similarity.toFixed(2)}`),
      null),
    who && el("p", { class: "sc-who" }, who),
    el("dl", {},
      el("dt", {}, "받은 약"), el("dd", {}, drugFlow(el, t.adjuvant)),
      el("dt", {}, "방사선"), el("dd", {}, t.radiation ? "받음" : "기록 없음"),
      el("dt", {}, "결과"), el("dd", {}, outcomeBadge(el, n.outcome), n.outcome.alive === false ? el("span", { class: "sc-small" }, " · 사망") : null),
      t.after_recurrence ? [el("dt", {}, "재발 후 약"), el("dd", {}, drugFlow(el, t.after_recurrence))] : null),
    n.treatment.timeline ? el("div", { class: "sc-minibox" }, el("span", { class: "sc-small" }, "진단 후 약 타임라인"), miniTimeline(n, maxY || Math.max(1, Math.ceil(n.outcome.followup_years || 1)))) : null,
    n.notes.length ? el("p", { class: "sc-small warn" }, n.notes.join(" · ")) : null);
}

// 판독 환자와 찾은 방법을 맨 위에 (피드백: 환자 정보 · 필터 의도가 안 보임)
function queryCard(ui, d, patient) {
  const { el } = ui;
  const q = d.query;
  const chip = (label, value) => el("span", { class: "sc-chip on" }, el("em", {}, label), value);
  const who = [patient?.id || q.patient_ref, patient?.age != null ? `${patient.age}세` : null, patient?.histology].filter((v) => v && v !== "—");
  const fixed = q.filters_used.map((f) => chip(FILTER_WORDS[f] || f, q[f]));
  const dropped = q.filters_requested.filter((f) => !q.filters_used.includes(f));
  return el("section", { class: "ui-card sc-wide sc-query" },
    el("div", { class: "sc-qrow" },
      el("span", { class: "sc-qtag" }, "판독 환자"),
      el("b", { class: "sc-qwho" }, who.join(" · ")),
      el("div", { class: "sc-chips" }, fixed)),
    el("ol", { class: "sc-how" },
      el("li", {}, el("b", {}, "고정 조건"), `${q.filters_used.map((f) => FILTER_WORDS[f] || f).join(" · ")}이 이 환자와 같은 TCGA 과거 환자만 남김 → `, el("b", { class: "num" }, `${q.candidates}명`)),
      el("li", {}, el("b", {}, "비교"), "그중 가장 가까운 ", el("b", { class: "num" }, `${d.summary.neighbors}명`), el("span", { class: "sc-small" }, ` (기준: ${d.input.basis})`)),
      dropped.length ? el("li", {}, el("b", {}, "뺀 조건"), dropped.map((f) => `${FILTER_WORDS[f] || f}(${q[f] == null ? "정보 없음" : "후보가 적음"})`).join(" · ")) : null),
    el("p", { class: "sc-note" }, el("b", {}, "과거 사례 · 권고 아님"), d.warning),
    ...(d.context_notes || []).map((x) => el("p", { class: "sc-note" }, el("b", {}, "주의"), x)));
}

// 가장 비슷한 3명: 누구 · 받은 약 · 결과를 한눈에
function topCard(ui, d) {
  const { el } = ui;
  const top = d.neighbors.slice(0, 3);
  if (!top.length) return el("section", { class: "ui-card sc-wide" }, el("p", { class: "sc-note" }, el("b", {}, "결과 없음"), "조건에 맞는 과거 환자가 없습니다."));
  return card(el, { title: `가장 비슷한 ${top.length}명`, sub: "누가 비슷한가 → 어떤 약을 받았나 → 재발했나", wide: true },
    el("div", { class: "sc-top" }, (() => {
      const maxY = Math.max(1, Math.ceil(Math.max(...top.map((n) => n.outcome.followup_years || 0))));   // 세 카드 같은 눈금
      return top.map((n) => patientBlock(el, n, { maxY }));
    })()),
    src(el, "받은 약: 진단 후 1년 안 기록", "결과: TCGA-CDR 무진행 기간(PFI) 기준 재발", "TCGA-BRCA (GDC)"));
}

// 비슷한 n명을 재발 / 재발 없음으로 나눠 받은 약 비교 (군별 경과를 대신함)
function splitCard(ui, d) {
  const { el } = ui;
  const rec = d.neighbors.filter((n) => n.outcome.recurrence);
  const non = d.neighbors.filter((n) => !n.outcome.recurrence);
  const row = (n) => el("li", {},
    el("span", { class: "sc-rank" }, `${n.rank}위`, el("span", { class: "sc-nm2" }, idOf(n))),
    drugFlow(el, n.treatment.adjuvant),
    el("span", { class: "sc-meta2" },
      n.notes.some((x) => x.startsWith("추적")) ? el("span", { class: "sc-st st-off" }, "추적 짧음") : null,
      el("span", { class: "sc-small num" }, n.outcome.followup_years == null ? "" : `${n.outcome.followup_years}년`)));
  const col = (title, cls, list) => el("div", { class: `sc-col ${cls}` },
    el("h4", {}, title, el("span", { class: "num" }, ` ${list.length}명`)),
    list.length ? el("ul", {}, list.map(row)) : el("p", { class: "sc-none" }, "없음"));
  return card(el, { title: `비슷한 ${d.summary.neighbors}명: 재발한 환자와 재발 없는 환자의 치료`, wide: true },
    el("div", { class: "sc-split" }, col("재발", "rec", rec), col("재발 없음", "ok", non)),
    el("p", { class: "sc-note" }, el("b", {}, "읽을 때 주의"),
      "숫자가 작아 비교 근거가 되지 않습니다. 치료는 무작위로 정해지지 않았고, 추적 기간이 다르며, TCGA는 다른 나라 · 시기 자료입니다."));
}

// 순위별 보기: 번호를 눌러 한 명씩 (평소엔 접어 둠)
function rankCard(ui, d) {
  const { el } = ui;
  if (!d.neighbors.length) return null;
  const view = el("div", { class: "sc-rankview" });
  const show = (n, btn) => {
    for (const b of bar.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === btn));
    view.replaceChildren(patientBlock(el, n));
  };
  const bar = el("div", { class: "sc-rankbar", role: "group", "aria-label": "순위 고르기" },
    d.neighbors.map((n) => el("button", { type: "button", class: n.outcome.recurrence ? "rec" : "", "aria-pressed": "false",
      onclick: (e) => show(n, e.currentTarget) }, `${n.rank}위`)));
  show(d.neighbors[0], bar.querySelector("button"));
  const order = d.query.embedding ? "H&E 사진 유사도 순" : "임상 조건 · 나이가 가까운 순";
  return el("details", { class: "ui-card sc-wide sc-rank", id: "sc-rank" },
    el("summary", {}, el("h3", { class: "ui-section-title" }, `순위별로 보기 (${d.neighbors.length}명)`), el("span", { class: "sc-sub" }, `${order} · 빨간 번호는 재발`)),
    bar, view,
    src(el, `${d.provenance.data}`, `검색 DB ${d.provenance.db}`, d.query.embedding ? `사진 특징 ${d.provenance.features}` : "사진 없이 찾음"));
}

// ── 참고 자료 ──
// 참고 자료 2. 추적 경과: 환자마다 한 줄 (받은 치료 군 색), 끝에 재발(빨강) 또는 추적 끝 (12/17: 처음 그림으로 되돌림)
function followCard(ui, d) {
  const { el } = ui;
  const ns = d.neighbors.filter((n) => n.outcome.followup_years != null);
  if (!ns.length) return null;
  const max = Math.max(1, Math.ceil(Math.max(...ns.map((n) => n.outcome.followup_years))));
  const W = 640, L = 130, R = 16, rowH = 22, top = 8;   // 왼쪽 이름 칸: "N위 VH-T0000" 왼쪽 정렬
  const H = top + ns.length * rowH + 28;
  const x = (y) => L + ((W - L - R) * y) / max;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "sc-fu");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `비슷한 환자 ${ns.length}명의 추적 기간과 재발`);
  const parts = [];
  for (let yr = 0; yr <= max; yr += 1) {
    parts.push(`<line class="grid" x1="${x(yr)}" x2="${x(yr)}" y1="${top}" y2="${H - 22}"/>`,
      `<text class="tick" x="${x(yr)}" y="${H - 6}" text-anchor="middle">${yr}년</text>`);
  }
  ns.forEach((n, i) => {
    const y = top + i * rowH + rowH / 2;
    const g = groupOf(n.treatment);
    const end = x(n.outcome.followup_years);
    parts.push(`<text class="lab" x="4" y="${y + 4}"><tspan class="rk">${n.rank}위</tspan><tspan x="36">${esc(idOf(n))}</tspan></text>`,
      `<line class="ln ${g === "chemo_hormone" || g === "her2" ? "a" : "c"}" x1="${x(0)}" x2="${end}" y1="${y}" y2="${y}"/>`,
      n.outcome.recurrence
        ? `<rect class="ev" x="${end - 5}" y="${y - 5}" width="10" height="10"/>`
        : `<line class="cen" x1="${end}" x2="${end}" y1="${y - 6}" y2="${y + 6}"/>`);
  });
  svg.innerHTML = parts.join("");
  return card(el, { title: "추적 경과", sub: `${ns.length}명 · 0–${max}년`, id: "sc-fu", wide: true },
    svg,
    el("div", { class: "sc-lg" },
      el("span", {}, el("i", { class: "a" }), "항암 포함"), el("span", {}, el("i", { class: "c" }), "내분비 단독 · 기타"),
      el("span", {}, el("i", { class: "d" }), "재발"), el("span", {}, el("i", { class: "e" }), "추적 끝 (재발 없음)")),
    src(el, "경과: TCGA-CDR 무진행 기간(PFI)", "추적 기간은 환자마다 다름"));
}

function render(ui, root, out, result, patient) {
  const { el } = ui;
  const d = result.data;
  const s = d.summary;
  // 큰 제목은 화면 이름 대신 결론 한 문장 (시안 규칙)
  root.querySelector(".cx-title h1").textContent = s.neighbors
    ? `비슷한 환자 ${s.neighbors}명 중 ${s.recurrence}명이 재발했습니다`
    : "조건에 맞는 과거 환자가 없습니다";
  // 순서 (12/17 팀 피드백): 판독 환자 · 찾은 방법 → 가장 비슷한 3명(약 · 재발) → 재발/무재발 치료 → 순위별(접힘) → 참고 자료
  out.replaceChildren(...[queryCard(ui, d, patient), glanceCard(ui, d), topCard(ui, d), splitCard(ui, d), rankCard(ui, d),
    el("h2", { class: "sc-refhead" }, "참고 자료"), treatmentCard(ui, d), followCard(ui, d)].filter(Boolean),
    el("p", { class: "ui-muted sc-meta" }, `결과 형식 ${d.version} · ${result.created_at || d.provenance.created_at}`));
  root.querySelector(".sc-tabs").hidden = false;
}

function tabs(ui, root) {
  const { el } = ui;
  const go = (id, btn) => {
    for (const b of root.querySelectorAll(".sc-tabs button")) b.setAttribute("aria-pressed", String(b === btn));
    const target = id ? root.querySelector(`#${id}`) : root;
    if (target && target.tagName === "DETAILS") target.open = true;
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const bar = el("div", { class: "sc-tabs", hidden: true },
    [["핵심 결과", null], ["순위별 보기", "sc-rank"], ["참고 자료", "sc-ref"]].map(([label, id], i) =>
      el("button", { type: "button", "aria-pressed": String(i === 0), onclick: (e) => go(id, e.currentTarget) }, label)));
  root.querySelector(".cx-title .cx-sp").after(bar);
}

export async function mount(root, ctx) {
  const out = root.querySelector('[data-slot="result"]');
  const btn = root.querySelector('[data-action="run"]');
  tabs(ctx.ui, root);
  btn.addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(ctx.ui.el("p", { class: "ui-muted" }, "찾는 중…"));
    try {
      render(ctx.ui, root, out, await ctx.run(), ctx.patient);
      btn.textContent = "다시 찾기";
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });

  // 이 환자의 저장된 결과(runs/<환자>/similar_cases.json)가 있으면 버튼을 누르지 않아도 바로 보여 줌.
  // 예전 형식이라 못 그리면 조용히 넘어가고, 버튼으로 다시 찾으면 됨
  try {
    const saved = (await ctx.results()).similar_cases;
    if (saved && saved.data && saved.data.summary) {
      out.hidden = false;
      render(ctx.ui, root, out, saved, ctx.patient);
      btn.textContent = "다시 찾기";
    }
  } catch (err) {
    console.warn("유사 환자: 저장된 결과를 그리지 못함", err);
    out.hidden = true;
    out.replaceChildren();
  }
}

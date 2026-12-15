// 병리적 유사 환자 조회 화면 (담당 D). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// 결과 data는 modules/similar_cases/schemas/similar_patients.schema.json 형식입니다.
// 배치는 시안 web/design/similar-patients.html을 따릅니다 (카드 ↔ 결과 값 짝은 web/design/README.md 12-2절 표).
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

// 1. 임상 필터: 쓴 조건은 파란 칩, 정보가 없거나 후보가 적어 뺀 조건은 흰 칩
function filterCard(ui, d) {
  const { el } = ui;
  const q = d.query;
  const chip = (label, value, on) => el("span", { class: `sc-chip${on ? " on" : ""}` }, el("em", {}, label), value);
  const chips = q.filters_requested.map((f) => {
    if (q.filters_used.includes(f)) return chip(FILTER_WORDS[f] || f, q[f], true);
    return chip(FILTER_WORDS[f] || f, q[f] == null ? "정보 없음" : `${q[f]} · 후보가 적어 뺌`, false);
  });
  return el("section", { class: "ui-card sc-wide" },
    el("div", { class: "sc-frow" },
      el("h3", { class: "ui-section-title" }, "임상 필터"),
      el("div", { class: "sc-chips" }, chips,
        chip("비교 기준", d.input.basis, false),
        chip("보여줄 환자 수", `${d.summary.neighbors}명`, false)),
    ),
    el("p", { class: "sc-note" }, el("b", {}, "과거 사례 · 권고 아님"), d.warning),
    ...(d.context_notes || []).map((x) => el("p", { class: "sc-note" }, el("b", {}, "주의"), x)),
    src(el, `입력: ${d.input.source}`, `같은 조건 후보 ${q.candidates}명`));
}

// 2. 받은 치료: 가장 비슷한 n명 비율(막대) vs 같은 조건 전체 비율(세로 선)
function treatmentCard(ui, d) {
  const { el } = ui;
  const s = d.summary;
  const p = d.pool_summary;
  const rows = [["항암", "chemo"], ["내분비", "hormone"], ["HER2 표적", "her2_targeted"], ["방사선", "radiation"], ["재발", "recurrence"]];
  return card(el, { title: "받은 치료 비교", sub: `비슷한 ${s.neighbors}명 vs 같은 조건 ${p.patients}명` },
    el("div", { class: "sc-feats" }, rows.map(([label, key]) =>
      el("div", { class: "sc-fb" },
        el("span", {}, label),
        el("i", {}, el("em", { style: `width:${pct(s[key], s.neighbors)}%` }), el("u", { style: `left:${pct(p[key], p.patients)}%` })),
        el("b", { class: "num" }, `${s[key] ?? 0}/${s.neighbors}`)))),
    el("div", { class: "sc-lg" }, el("span", {}, el("i", { class: "a" }), `비슷한 ${s.neighbors}명`), el("span", {}, el("i", { class: "b" }), `같은 조건 ${p.patients}명 비율`)),
    src(el, "진단 후 1년 안 보조요법 기록", "TCGA-BRCA (GDC)"));
}

// 3. 군별 경과: 받은 치료 군마다 환자 수 · 재발 수
function groupCard(ui, d) {
  const { el } = ui;
  const counts = new Map();
  for (const n of d.neighbors) {
    const g = groupOf(n.treatment);
    const c = counts.get(g) || { n: 0, rec: 0 };
    c.n += 1;
    c.rec += n.outcome.recurrence ? 1 : 0;
    counts.set(g, c);
  }
  const rows = Object.keys(GROUPS).filter((g) => counts.has(g)).map((g) =>
    el("tr", {}, el("td", { class: "l" }, el("span", { class: `sc-st ${GROUPS[g][1]}` }, GROUPS[g][0])),
      el("td", { class: "num" }, counts.get(g).n), el("td", { class: "num" }, counts.get(g).rec)));
  const grp = d.group;
  return card(el, { title: "군별 경과", sub: `비슷한 ${d.summary.neighbors}명` },
    el("div", { class: "sc-tw" }, el("table", { class: "ui-table" },
      el("thead", {}, el("tr", {}, ["군", "환자", "재발"].map((h) => el("th", {}, h)))), el("tbody", {}, rows))),
    el("p", { class: "sc-note" }, el("b", {}, "읽을 때 주의"),
      "숫자가 작아 비교 근거가 되지 않습니다. 치료는 무작위로 정해지지 않았고, 추적 기간이 다르며, TCGA는 다른 나라 · 시기 자료입니다."),
    src(el, `같은 임상 군 전체 (${grp.name}): ${grp.patients}명 중 재발 ${grp.recurrence}명`));
}

// 4. 사례 목록
function caseCard(ui, d) {
  const { el } = ui;
  const hasSim = d.neighbors.some((n) => n.similarity != null);
  const head = ["#", hasSim ? "유사도" : null, "환자", "군", "받은 치료", "경과", "ID"].filter(Boolean);
  const rows = d.neighbors.map((n) => {
    const c = n.clinical;
    const g = groupOf(n.treatment);
    const years = n.outcome.followup_years;
    const outcome = n.outcome.recurrence
      ? el("span", { class: "sc-st st-up" }, years == null ? "재발" : `${years}년 재발`)
      : (years == null ? "재발 없음" : `${years}년 무재발`);
    return el("tr", {},
      el("td", { class: "num" }, n.rank),
      hasSim && el("td", { class: "num" }, n.similarity == null ? "—"
        : [el("span", { class: "sc-sim" }, el("i", { style: `width:${Math.round(n.similarity * 100)}%` })), n.similarity.toFixed(2)]),
      el("td", { class: "l" }, `${c.age ?? "?"}세 · ${c.pt || "?"} ${c.pn || "?"}`, el("div", { class: "sc-small" }, c.histology || "")),
      el("td", {}, el("span", { class: `sc-st ${GROUPS[g][1]}` }, GROUPS[g][0])),
      el("td", { class: "l wrap" }, n.treatment.adjuvant || "기록 없음",
        n.notes.length ? el("div", { class: "sc-small warn" }, n.notes.join(" · ")) : null),
      el("td", {}, outcome),
      el("td", { class: "mono" }, n.patient_ref));
  });
  const order = d.query.embedding ? "조건이 같은 환자 중 H&E 사진 유사도 순" : "조건이 같은 환자 중 임상 조건 · 나이가 가까운 순";
  return card(el, { title: "사례 목록", sub: order, id: "sc-list", wide: true },
    d.neighbors.length
      ? el("div", { class: "sc-tw" }, el("table", { class: "ui-table" }, el("thead", {}, el("tr", {}, head.map((h) => el("th", {}, h)))), el("tbody", {}, rows)))
      : el("p", { class: "sc-note" }, el("b", {}, "결과 없음"), "조건에 맞는 과거 환자가 없습니다."),
    src(el, `${d.provenance.data}`, `검색 DB ${d.provenance.db}`, d.query.embedding ? `사진 특징 ${d.provenance.features}` : "사진 없이 찾음"));
}

// 5. 추적 경과: 환자마다 0년부터 마지막 추적(또는 재발)까지 한 줄
function followCard(ui, d) {
  const { el } = ui;
  const ns = d.neighbors.filter((n) => n.outcome.followup_years != null);
  if (!ns.length) return null;
  const max = Math.max(1, Math.ceil(Math.max(...ns.map((n) => n.outcome.followup_years))));
  const W = 640, L = 64, R = 16, rowH = 22, top = 8;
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
    parts.push(`<text class="lab" x="${L - 8}" y="${y + 4}" text-anchor="end">#${n.rank}</text>`,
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

function render(ui, root, out, result) {
  const { el } = ui;
  const d = result.data;
  const s = d.summary;
  // 큰 제목은 화면 이름 대신 결론 한 문장 (시안 규칙)
  root.querySelector(".cx-title h1").textContent = s.neighbors
    ? `비슷한 환자 ${s.neighbors}명 중 ${s.recurrence}명이 재발했습니다`
    : "조건에 맞는 과거 환자가 없습니다";
  out.replaceChildren(...[filterCard(ui, d), treatmentCard(ui, d), groupCard(ui, d), caseCard(ui, d), followCard(ui, d)].filter(Boolean),
    el("p", { class: "ui-muted sc-meta" }, `결과 형식 ${d.version} · ${result.created_at || d.provenance.created_at}`));
  root.querySelector(".sc-tabs").hidden = false;
}

function tabs(ui, root) {
  const { el } = ui;
  const go = (id, btn) => {
    for (const b of root.querySelectorAll(".sc-tabs button")) b.setAttribute("aria-pressed", String(b === btn));
    const target = id ? root.querySelector(`#${id}`) : root;
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const bar = el("div", { class: "sc-tabs", hidden: true },
    [["개요", null], ["사례 목록", "sc-list"], ["추적 경과", "sc-fu"]].map(([label, id], i) =>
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
      render(ctx.ui, root, out, await ctx.run());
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
      render(ctx.ui, root, out, saved);
      btn.textContent = "다시 찾기";
    }
  } catch {
    out.hidden = true;
    out.replaceChildren();
  }
}

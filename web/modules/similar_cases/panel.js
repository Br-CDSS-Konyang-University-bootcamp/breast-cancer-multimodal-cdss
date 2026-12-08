// 병리적 유사 환자 조회 화면 (담당 D). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// 결과 data는 modules/similar_cases/schemas/similar_patients.schema.json 형식입니다.
const FILTER_WORDS = { subtype: "아형", pt_group: "종양 크기(pT)", pn_group: "림프절(pN)" };

function treatmentText(t) {
  const kinds = [t.chemo && "항암", t.hormone && "호르몬", t.her2_targeted && "HER2 표적", t.radiation && "방사선"].filter(Boolean);
  return { kinds: kinds.length ? kinds.join(" · ") : "기록 없음", drugs: t.adjuvant };
}

function outcomeBadge(ui, o) {
  const years = o.followup_years == null ? "" : ` (추적 ${o.followup_years}년)`;
  return o.recurrence ? ui.badge(`재발${years}`, "danger") : ui.badge(`재발 없음${years}`, "ok");
}

function neighborTable(ui, neighbors) {
  const { el } = ui;
  const head = el("tr", {}, ["순위", "과거 환자", "나이", "병기", "조직형", "받은 치료 (진단 후 1년)", "경과", "주의"].map((h) => el("th", {}, h)));
  const rows = neighbors.map((n) => {
    const t = treatmentText(n.treatment);
    const c = n.clinical;
    return el("tr", {},
      el("td", {}, String(n.rank)),
      el("td", {}, el("span", { class: "ui-code nowrap" }, n.patient_ref),
        el("div", { class: "ui-muted common" }, n.common.join(", "))),
      el("td", {}, c.age ?? "—"),
      el("td", {}, `${c.pt || "?"} ${c.pn || "?"}`),
      el("td", { class: "ui-muted" }, c.histology || "—"),
      el("td", {}, el("strong", {}, t.kinds), el("div", { class: "ui-muted drugs" }, t.drugs)),
      el("td", { class: "nowrap" }, outcomeBadge(ui, n.outcome)),
      el("td", { class: "notes" }, n.notes.map((x) => el("div", {}, x))));
  });
  return el("table", { class: "ui-table" }, el("thead", {}, head), el("tbody", {}, rows));
}

function counts(ui, s) {
  const { el } = ui;
  const items = [["항암", s.chemo], ["호르몬", s.hormone], ["HER2 표적", s.her2_targeted], ["방사선", s.radiation], ["재발", s.recurrence]];
  return el("div", { class: "ui-row counts" },
    items.map(([k, v]) => el("div", { class: "count" }, el("span", { class: "num" }, `${v ?? 0}/${s.neighbors}`), el("span", { class: "ui-muted" }, k))));
}

function render(ui, target, result) {
  const { el } = ui;
  const d = result.data;
  const q = d.query;
  const used = q.filters_used.map((f) => FILTER_WORDS[f] || f).join(" · ");
  const word = (f) => FILTER_WORDS[f] || f;
  const missing = q.relaxed.filter((f) => q[f] == null);   // 입력에 없던 조건
  const dropped = q.relaxed.filter((f) => q[f] != null);   // 후보가 10명보다 적어서 뺀 조건
  const relaxed = [missing.length && `정보 없음: ${missing.map(word).join(", ")}`,
    dropped.length && `후보가 적어 뺌: ${dropped.map(word).join(", ")}`].filter(Boolean).join(" · ");
  target.replaceChildren(...[
    el("div", { class: "ui-card-head" },
      el("h3", { class: "ui-section-title" }, result.summary),
      el("span", { class: "ui-muted" }, result.created_at)),
    el("div", { class: "ui-alert ui-alert-warn" }, d.warning),
    ...d.context_notes.map((x) => el("div", { class: "ui-alert ui-alert-warn" }, x)),
    el("p", { class: "ui-muted" }, `같은 조건: ${used}${relaxed ? ` (${relaxed})` : ""} · 입력: ${d.input.source} · 비교 기준: ${d.input.basis}`),
    counts(ui, d.summary),
    d.neighbors.length ? neighborTable(ui, d.neighbors) : el("div", { class: "ui-alert ui-alert-warn" }, "조건에 맞는 과거 환자가 없습니다"),
    el("p", { class: "ui-muted" }, `같은 임상 군 전체 (${d.group.name}): ${d.group.patients}명 중 재발 ${d.group.recurrence}명 · 데이터 ${d.provenance.data}`),
  ]);
}

export function mount(root, ctx) {
  const out = root.querySelector('[data-slot="result"]');
  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(ctx.ui.el("p", { class: "ui-muted" }, "찾는 중…"));
    try {
      render(ctx.ui, out, await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });
}

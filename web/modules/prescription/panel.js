// 처방 추천 (mini) 화면 (담당 공동). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
const REIMB = {
  covered: ["급여", "ok"],
  covered_conditions_unverified: ["급여 (조건 확인 필요)", "warn"],
  offlabel_approved: ["허가초과 인정", "info"],
  no_criteria: ["급여 기준 없음", "neutral"],
};

function optionsTable(ui, options) {
  const { el } = ui;
  const head = el("tr", {}, ["순위", "처방", "근거 수준", "급여", "급여 사유"].map((h) => el("th", {}, h)));
  const rows = options.map((o) => {
    const [label, tone] = REIMB[o.reimbursement] || [o.reimbursement || "—", "neutral"];
    return el("tr", {},
      el("td", {}, `${o.rank}안`),
      el("td", {}, el("strong", {}, o.therapy || "—"), el("div", { class: "ui-muted" }, o.drugs.join(", "))),
      el("td", {}, o.evidence || "—"),
      el("td", {}, ui.badge(label, tone)),
      el("td", { class: "ui-muted" }, o.reimbursement_reason || ""));
  });
  return el("table", { class: "ui-table" }, el("thead", {}, head), el("tbody", {}, rows));
}

function render(ui, target, result) {
  const { el } = ui;
  const d = result.data;
  target.replaceChildren(...[
    el("div", { class: "ui-card-head" },
      el("h3", { class: "ui-section-title" }, result.summary),
      el("span", { class: "ui-muted" }, `${d.chart_ref} · ${d.model || ""} · ${result.created_at}`)),
    d.options.length ? optionsTable(ui, d.options) : el("div", { class: "ui-alert ui-alert-warn" }, d.out_of_scope_reason || "처방 후보 없음"),
    d.supportive_options.length ? el("p", { class: "ui-muted" }, `보조 약물: ${d.supportive_options.join(", ")}`) : null,
    d.schema_errors ? el("div", { class: "ui-alert ui-alert-warn" }, `형식 검사 오류 ${d.schema_errors}건`) : null,
  ].filter(Boolean));
}

export function mount(root, ctx) {
  const out = root.querySelector('[data-slot="result"]');
  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(ctx.ui.el("p", { class: "ui-muted" }, "추천 중… (저장된 결과가 없으면 LLM이 몇 분 걸립니다)"));
    try {
      render(ctx.ui, out, await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });
}

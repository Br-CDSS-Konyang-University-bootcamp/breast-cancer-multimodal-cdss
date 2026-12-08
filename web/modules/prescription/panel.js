// 처방 추천 (mini) 화면 (담당 공동). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// ctx.run()은 mini 화면 서버를 띄우고 {screen_url, 최신 확정 · 추천 · 의사 선택}을 돌려준다 (modules/prescription/module.py).
const REIMB = {
  covered: ["급여", "ok"],
  covered_conditions_unverified: ["급여 (조건 확인 필요)", "warn"],
  offlabel_approved: ["허가초과 인정", "info"],
  no_criteria: ["급여 기준 없음", "neutral"],
};

function renderSummary(ui, target, result) {
  const { el } = ui;
  const d = result.data;
  const parts = [el("div", { class: "ui-card-head" },
    el("strong", {}, result.summary),
    el("span", { class: "ui-muted" }, `가져온 시각 ${result.created_at}`))];
  if (d.decision) {
    parts.push(el("div", { class: "ui-alert" },
      `의사 선택 (${d.decision.decided_at}): ${d.decision.therapy || d.decision.action}`
      + (d.decision.selected_rank ? ` · ${d.decision.selected_rank}안` : "")));
  }
  if (d.options.length) {
    parts.push(el("table", { class: "ui-table" },
      el("thead", {}, el("tr", {}, ["순위", "처방", "근거 수준", "급여"].map((h) => el("th", {}, h)))),
      el("tbody", {}, d.options.map((o) => {
        const [label, tone] = REIMB[o.reimbursement] || [o.reimbursement || "—", "neutral"];
        return el("tr", {}, el("td", {}, `${o.rank}안`), el("td", {}, o.therapy || "—"),
          el("td", {}, o.evidence || "—"), el("td", {}, ui.badge(label, tone)));
      }))));
  }
  target.replaceChildren(...parts);
}

export async function mount(root, ctx) {
  const summary = root.querySelector('[data-slot="summary"]');
  const frame = root.querySelector('[data-slot="frame"]');
  const newtab = root.querySelector('[data-slot="newtab"]');

  async function refresh(openFrame) {
    try {
      const result = await ctx.run();
      if (openFrame) {
        frame.src = result.data.screen_url;
        newtab.href = result.data.screen_url;
        newtab.hidden = false;
      }
      renderSummary(ctx.ui, summary, result);
    } catch (err) {
      ctx.ui.renderError(summary, err);
    }
  }

  root.querySelector('[data-action="refresh"]').addEventListener("click", () => refresh(false));
  await refresh(true);
}

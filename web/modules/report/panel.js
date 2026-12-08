// 통합 리포트 화면 (담당 D). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
export async function mount(root, ctx) {
  const { el } = ctx.ui;
  const upstream = root.querySelector('[data-slot="upstream"]');
  const out = root.querySelector('[data-slot="result"]');

  async function showUpstream() {
    try {
      const results = Object.values(await ctx.results()).filter((r) => r.module !== "report");
      upstream.replaceChildren(results.length
        ? el("table", { class: "ui-table" }, el("tbody", {}, results.map((r) =>
            el("tr", {}, el("th", {}, r.module), el("td", {}, r.summary), el("td", { class: "ui-muted" }, r.created_at)))))
        : el("p", { class: "ui-muted" }, "아직 실행한 모듈이 없습니다."));
    } catch (err) {
      ctx.ui.renderError(upstream, err);
    }
  }

  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(el("p", { class: "ui-muted" }, "만드는 중…"));
    try {
      ctx.ui.renderResult(out, await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });

  await showUpstream();
}

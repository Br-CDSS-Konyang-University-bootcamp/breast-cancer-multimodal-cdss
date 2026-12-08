// 처방 추천 (mini) 화면 (담당 공동). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
export function mount(root, ctx) {
  const out = root.querySelector('[data-slot="result"]');
  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(ctx.ui.el("p", { class: "ui-muted" }, "실행 중…"));
    try {
      ctx.ui.renderResult(out, await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });
}

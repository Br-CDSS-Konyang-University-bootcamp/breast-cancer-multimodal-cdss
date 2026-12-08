// 처방 추천 (mini) 화면 (담당 공동). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// ctx.run()은 mini 화면 서버를 띄우고 {screen_url, 최신 확정 · 추천 · 의사 선택}을 돌려준다 (modules/prescription/module.py).
export async function mount(root, ctx) {
  const frame = root.querySelector('[data-slot="frame"]');
  const error = root.querySelector('[data-slot="error"]');

  try {
    const result = await ctx.run();
    frame.src = `${result.data.screen_url}&embed=1`;   // embed=1: mini의 찾기 · 사례 칸을 숨김 (환자는 사이드바에서 고름)
  } catch (err) {
    error.hidden = false;
    ctx.ui.renderError(error, err);
  }

  // 화면을 떠날 때 mini의 최신 확정 · 추천 · 의사 선택을 한 번 더 가져와 저장한다 (통합 리포트가 읽음)
  return () => { ctx.run().catch(() => {}); };
}

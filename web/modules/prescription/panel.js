// 처방 추천 (mini) 화면 (담당 공동). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// ctx: patient(환자), module(사이드바 정보), ui(공용 도구), run()(서버 실행), results()(앞 모듈 결과)
// ctx.run()은 mini 화면 서버를 띄우고 {screen_url, 최신 확정 · 추천 · 의사 선택}을 돌려준다 (modules/prescription/module.py).
export async function mount(root, ctx) {
  const frame = root.querySelector('[data-slot="frame"]');
  const error = root.querySelector('[data-slot="error"]');

  try {
    const result = await ctx.run();
    // embed=1: mini의 찾기 · 사례 칸을 숨김 (환자는 사이드바에서 고름)
    // input=llm: 입력값 기본을 [입력 모듈 LLM]으로 (차트를 LLM이 읽음, CDSS_LLM_HOST 필요). [정답]은 화면에서 바꿀 수 있음
    frame.src = `${result.data.screen_url}&embed=1&input=llm`;
  } catch (err) {
    error.hidden = false;
    ctx.ui.renderError(error, err);
  }

  // 화면을 떠날 때 mini의 최신 확정 · 추천 · 의사 선택을 한 번 더 가져와 저장한다 (통합 리포트가 읽음)
  return () => { ctx.run().catch(() => {}); };
}

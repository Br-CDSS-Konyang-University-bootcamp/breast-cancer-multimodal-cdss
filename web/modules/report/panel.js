// 통합 리포트 화면. mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 서버 report.run()이 만든 data.sections(모듈마다 한 칸)를 그대로 그립니다. 문장은 modules/report/module.py에서 만듭니다.
const STATE_LABEL = { ok: null, no_result: "결과 없음", not_run: "실행 전", off: "해당 없음" };

export async function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const upstream = root.querySelector('[data-slot="upstream"]');
  const out = root.querySelector('[data-slot="result"]');

  function patientLine(p) {
    const parts = [p.id, p.source, p.age != null ? `${p.age}세` : null, p.histology, p.subtype, p.stage_label].filter(Boolean);
    return el("p", { class: "rp-patient" }, parts.join(" · "));
  }

  function sectionCard(s) {
    const muted = s.state !== "ok";
    const head = el("div", { class: "rp-head" },
      el("h3", { class: "rp-title" }, s.title),
      muted ? badge(STATE_LABEL[s.state] || s.state) : badge(s.headline, s.tone));
    const body = el("div", { class: "rp-body" },
      muted ? el("p", { class: "ui-muted" }, s.headline) : null,
      s.lines.length ? el("ul", { class: "rp-lines" }, s.lines.filter(Boolean).map((t) => el("li", {}, t))) : null,
      s.cautions.length ? el("div", { class: "rp-cautions" }, el("b", {}, "주의"),
        el("ul", {}, s.cautions.map((t) => el("li", {}, t)))) : null,
      s.source ? el("p", { class: "rp-source" }, `출처 · ${s.source}`) : null);
    const fig = s.image && s.image.uri
      ? el("figure", { class: "rp-figure" }, el("img", { src: s.image.uri, alt: `${s.title} 근거 그림` }),
          s.image.caption && s.image.caption.length
            ? el("figcaption", {}, [].concat(s.image.caption).map((t) => el("div", {}, t))) : null)
      : null;
    return el("section", { class: `ui-card rp-section${muted ? " rp-muted" : ""} rp-tone-${s.tone}`, "data-section": s.module },
      head, el("div", { class: fig ? "rp-grid" : "" }, body, fig));
  }

  function render(result) {
    const d = result.data || {};
    if (!Array.isArray(d.sections)) {
      ctx.ui.renderResult(out, result);
      return;
    }
    out.hidden = false;
    out.replaceChildren(
      el("div", { class: "rp-top" }, el("h2", {}, "환자 요약"), d.patient ? patientLine(d.patient) : null,
        el("p", { class: "ui-muted" }, `만든 시각 ${d.generated_at || result.created_at || "-"}`)),
      ...d.sections.map(sectionCard));
  }

  async function showUpstream() {
    try {
      const all = await ctx.results();
      const results = Object.values(all).filter((r) => r.module !== "report");
      upstream.replaceChildren(results.length
        ? el("table", { class: "ui-table" }, el("tbody", {}, results.map((r) =>
            el("tr", {}, el("th", {}, r.module), el("td", {}, r.summary), el("td", { class: "ui-muted" }, r.created_at)))))
        : el("p", { class: "ui-muted" }, "아직 실행한 모듈이 없습니다."));
      if (all.report) render(all.report);
    } catch (err) {
      ctx.ui.renderError(upstream, err);
    }
  }

  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(el("p", { class: "ui-muted" }, "만드는 중…"));
    try {
      render(await ctx.run());
      await showUpstream();
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });

  await showUpstream();
}

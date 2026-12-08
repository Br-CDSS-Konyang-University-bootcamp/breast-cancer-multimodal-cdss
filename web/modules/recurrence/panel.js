// 원격 재발 위험 예측 화면 (담당 C). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 결과 모양은 modules/recurrence/module.py run() → data {status, result, image, warnings}
// result: c2_report_export.py가 만든 JSON (prob_10y_distant, group, cuts, conditions, type_contribution, top_genes, ...)
export function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
  const pct = (x, d = 1) => `${(x * 100).toFixed(d)}%`;
  const signed = (x, d = 2) => `${x >= 0 ? "+" : ""}${x.toFixed(d)}`;
  const TONE = { low: "info", intermediate: "warn", high: "danger" };

  const card = (num, title, ...body) =>
    el("section", { class: "ui-card" },
      el("h3", { class: "ui-section-title" }, num ? el("span", { class: "rc-num" }, num) : null, title), ...body);

  // 저 / 중 / 고 막대 위 위치 (구간마다 같은 폭, 고위험 구간은 10–20%를 그림)
  function position(p, [c1, c2]) {
    const x = p < c1 ? p / c1 : p < c2 ? 1 + (p - c1) / (c2 - c1) : Math.min(2 + (p - c2) / c2, 2.97);
    return `${(x / 3) * 100}%`;
  }

  function conditionsCard(rec) {
    return card("1", "실행 조건",
      el("div", { class: "ui-row" }, ...rec.conditions.map((c) => badge(`${c.ok ? "✓" : "✗"} ${c.label}`, c.ok ? "ok" : "danger"))));
  }

  function probCard(rec) {
    const [c1, c2] = rec.cuts;
    return card("2", "10년 원격 재발 확률",
      el("p", { class: "ui-muted" }, "수술 후 10년 안에 먼 장기(뼈 · 폐 · 간 · 뇌 등)로 전이될 확률"),
      el("div", { class: "ui-row" },
        el("span", { class: `rc-prob ${rec.group}` }, pct(rec.prob_10y_distant)), badge(rec.group_label, TONE[rec.group])),
      el("div", { class: "rc-bar", role: "img", "aria-label": `${pct(rec.prob_10y_distant)}, ${rec.group_label}` },
        el("div", { class: "seg low" }), el("div", { class: "seg intermediate" }), el("div", { class: "seg high" }),
        el("div", { class: "mark", style: `left:${position(rec.prob_10y_distant, rec.cuts)}` }, el("span", {}, pct(rec.prob_10y_distant)))),
      el("div", { class: "rc-bar-labels" },
        el("span", {}, `저 (< ${pct(c1, 0)})`), el("span", {}, `중 (${pct(c1, 0)}–${pct(c2, 0)})`), el("span", {}, `고 (≥ ${pct(c2, 0)})`)),
      el("p", { class: "ui-muted" }, `저위험 환자 평균 ${pct(rec.low_risk_mean_prob)} · ${rec.disclaimer}`));
  }

  function evidenceCard(rec) {
    const types = Object.entries(rec.type_contribution);
    const up = types.filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 3);
    const down = types.filter(([, v]) => v < 0).sort((a, b) => a[1] - b[1]).slice(0, 3);
    const pills = (list, tone) => (list.length ? list.map(([t, v]) => badge(`${t} ${signed(v)}`, tone)) : [el("span", { class: "ui-muted" }, "없음")]);
    return card("3", "확률 근거: H&E로 예측한 유전자 type",
      el("table", { class: "ui-table" }, el("tbody", {},
        el("tr", {}, el("th", {}, "재발 점수 (저위험 평균 대비)"),
          el("td", {}, el("span", { class: "rc-sd" }, `${signed(rec.score_vs_low_sd)} SD`), ` · 재발 위험 약 ${rec.hazard_ratio_vs_low.toFixed(1)}배`)),
        el("tr", {}, el("th", {}, "점수를 올린 type"), el("td", {}, el("div", { class: "ui-row" }, ...pills(up, "danger")))),
        el("tr", {}, el("th", {}, "점수를 낮춘 type"), el("td", {}, el("div", { class: "ui-row" }, ...pills(down, "info")))),
        el("tr", {}, el("th", {}, "근거 값"), el("td", { class: "ui-muted" }, rec.basis)))),
      el("p", { class: "ui-muted" }, "SD = 환자 간 재발 점수 차이의 표준편차. type 값을 모두 더하면 저위험 평균 대비 점수가 됩니다 (확률이 아님)."));
  }

  function figureCard(src) {
    if (!src) return card(null, "유전자 설명 그림", el("p", { class: "ui-muted" }, "그림 파일이 결과 폴더에 없습니다."));
    return card(null, "유전자 설명 그림",
      el("figure", { class: "rc-figure" }, el("img", { src, alt: "유전자 type별 발현 차이 · 가중치 · 재발 점수 기여" }),
        el("figcaption", {}, "① 유전자 발현 차이(0 = 저위험 환자 평균) × ② 가중치 = ③ 재발 점수 기여. "
          + "가운데는 type마다 기여가 큰 유전자 4개, 왼쪽 히트맵은 272개 전체. 유전자 하나하나의 H&E 예측 정확도는 낮아 type 합으로 보는 것을 권합니다.")));
  }

  function render(record) {
    const d = record.data || {};
    out.hidden = false;
    if (d.status !== "ok") {
      out.replaceChildren(el("section", { class: "ui-card" },
        el("h3", { class: "ui-section-title" }, record.summary),
        el("div", { class: "ui-alert ui-alert-warn" }, d.reason || "결과를 불러오지 못했습니다")));
      return;
    }
    const rec = d.result;
    out.replaceChildren(
      el("section", { class: "ui-card rc-head" },
        el("div", { class: "ui-card-head" }, el("h3", { class: "ui-section-title" }, rec.title),
          el("span", { class: "ui-muted" }, record.created_at || ""))),
      ...(d.warnings || []).map((w) => el("div", { class: "ui-alert ui-alert-warn" }, w)),
      conditionsCard(rec),
      el("div", { class: "ui-grid" }, probCard(rec), evidenceCard(rec)),
      figureCard(d.image),
      el("p", { class: "rc-foot" }, `${rec.model.name} · ${rec.model.encoder} · ${rec.model.scores_file}`));
  }

  async function runNow() {
    out.hidden = false;
    out.replaceChildren(el("p", { class: "ui-muted" }, "불러오는 중…"));
    try {
      render(await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  }

  root.querySelector('[data-action="run"]').addEventListener("click", runNow);
  // 이 환자로 이미 실행한 결과가 있으면 바로 보여 줌
  Promise.resolve(ctx.results?.()).then((all) => { if (all && all.recurrence) render(all.recurrence); }).catch(() => {});
}

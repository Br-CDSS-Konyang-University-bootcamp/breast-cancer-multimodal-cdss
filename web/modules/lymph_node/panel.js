// 림프절 전이 예측 화면 (담당 A). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 결과 모양은 modules/lymph_node/module.py run() → data {status, result, images, warnings, split}
export function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
  const pct = (x) => `${Math.round(x * 100)}%`;

  const card = (title, ...body) =>
    el("section", { class: "ui-card" }, el("h3", { class: "ui-section-title" }, title), ...body);
  const figure = (src, caption, cls) =>
    src ? el("figure", { class: `ln-figure ${cls || ""}` }, el("img", { src, alt: caption }), el("figcaption", {}, caption)) : null;

  function headCard(rec, record) {
    const high = rec.risk_label === "전이 의심";
    const meter = el("div", { class: "ln-meter", role: "img", "aria-label": `전이 확률 ${pct(rec.p_node_positive)}, 기준 ${pct(rec.threshold)}` },
      el("div", { class: high ? "fill high" : "fill", style: `width:${pct(rec.p_node_positive)}` }),
      el("div", { class: "cut", style: `left:${pct(rec.threshold)}` }));
    return el("section", { class: "ui-card ln-head" },
      el("div", { class: "ui-card-head" },
        el("div", { class: "ui-row" }, badge(rec.risk_label, high ? "danger" : "ok"), el("span", { class: "ln-prob" }, `전이 확률 ${pct(rec.p_node_positive)}`)),
        el("span", { class: "ui-muted" }, `${rec.patient_id} · ${record.created_at || ""}`)),
      meter,
      el("p", { class: "ui-muted" }, `세로선 = 판정 기준 ${pct(rec.threshold)} (${rec.threshold_rule}). ${rec.bin_note}`),
      rec.alert ? el("div", { class: "ui-alert ui-alert-warn" }, rec.alert) : null);
  }

  function evidenceCard(rec, img) {
    const slide = figure(img.slide, rec.slide_image?.note || "슬라이드", "ln-map");
    const raised = figure(img.raised, "전이 확률을 가장 많이 올린 조각 3장", "ln-raised");
    const lowered = figure(img.lowered, "전이 확률을 가장 많이 내린 조각 3장 (저위험 판정은 이 조각을 꼭 확인)", "ln-lowered");
    const topk = figure(img.topk, rec.topk_note || "AI가 많이 본 조각");
    if (!slide && !raised && !lowered && !topk) {
      return card("근거 그림", el("p", { class: "ui-muted" }, "그림 파일이 결과 폴더에 없습니다 (contribution/ 폴더 확인)."));
    }
    // 왼쪽: 기여 지도, 오른쪽: 올린 조각 3장 · 내린 조각 3장을 위아래로 (저위험은 내린 조각이 위)
    const lowRisk = rec.risk_label !== "전이 의심";
    const tiles = el("div", { class: "ln-tiles" }, ...(lowRisk ? [lowered, raised] : [raised, lowered]), topk);
    return card("근거 그림 (설명용 · 진단 근거 아님)",
      slide ? el("div", { class: "ln-evidence" }, slide, tiles) : tiles);
  }

  // 핵 윤곽 색 (module2_ln/wsi_pipeline/nuclei.py COLORS, HoVer-Net PanNuke 종류)
  const NUCLEI = [["neo", "종양세포"], ["epi", "정상 상피세포"], ["con", "결합조직 세포"],
    ["inf", "염증세포"], ["dead", "죽은 세포"], ["none", "종류를 정하지 못한 핵"]];
  const nucleusLegend = () => el("ul", { class: "ln-legend", "aria-label": "핵 윤곽 색" },
    NUCLEI.map(([key, name]) => el("li", {}, el("span", { class: `sw ${key}`, "aria-hidden": "true" }), name)));

  function cellCard(cell, img) {
    if (!cell) return null;
    if (!cell.available) return card("AI가 본 곳의 세포 구성", el("p", { class: "ui-muted" }, cell.reason));
    const rows = [
      ["상피 세포 (종양 + 정상 상피)", cell.epithelial, cell.random_epithelial],
      ["결합조직", cell.connective, null],
      ["염증세포", cell.inflammatory, null],
    ].map(([name, v, r]) => el("tr", {}, el("th", {}, name), el("td", {}, pct(v)), el("td", {}, r == null ? "–" : pct(r))));
    return card("AI가 본 곳의 세포 구성 (설명용 · 판정에 쓰지 않음)",
      el("table", { class: "ui-table" },
        el("thead", {}, el("tr", {}, el("th", {}, "세포"), el("th", {}, "AI가 본 곳"), el("th", {}, "같은 슬라이드 무작위"))),
        el("tbody", {}, rows)),
      figure(img.cells, cell.image_note || "핵 윤곽"),
      img.cells ? nucleusLegend() : null,
      el("p", { class: "ui-muted" }, `조각 ${cell.n_patches}장 · 핵 ${cell.n_nuclei}개. ${cell.note}`));
  }

  function referenceCard(ref) {
    if (!ref) return null;
    const v = (x, f) => (x == null ? "–" : f(x));
    return card("참고 정보 (판정에 쓰지 않음)",
      el("table", { class: "ui-table" }, el("tbody", {},
        el("tr", {}, el("th", {}, "종양 추정 비율"), el("td", {}, `${v(ref.tumor_frac_est, pct)} (백분위 ${v(ref.tumor_frac_rank, pct)})`)),
        el("tr", {}, el("th", {}, "조직 조각 수"), el("td", {}, v(ref.n_patches, String))),
        el("tr", {}, el("th", {}, "잉크 비율"), el("td", {}, v(ref.ink_frac, pct))))),
      el("p", { class: "ui-muted" }, ref.note));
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
    const rec = d.result, img = d.images || {};
    out.replaceChildren(
      headCard(rec, record),
      ...(d.warnings || []).map((w) => el("div", { class: "ui-alert ui-alert-warn" }, w)),
      evidenceCard(rec, img),
      cellCard(rec.cell_composition, img),
      referenceCard(rec.reference),
      el("div", { class: "ln-foot" },
        el("span", {}, `${rec.disclaimer} · ${rec.model_version}`),
        rec.powered_by ? el("span", {}, rec.powered_by) : null));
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
  Promise.resolve(ctx.results?.()).then((all) => { if (all && all.lymph_node) render(all.lymph_node); }).catch(() => {});
}

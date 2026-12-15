// 림프절 전이 예측 화면 (담당 A). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 결과 모양은 modules/lymph_node/module.py run() → data {status, result, images, warnings, split}
// 배치는 시안 web/design/lymph-node.html: 왼쪽 판정, 오른쪽 판정 근거 · 자료 품질, 아래 넓게 "모델이 주목한 부위".
// 시안의 ROI 막대 · 배율 탭 · 영상 cN 비교는 결과에 값이 없어 만들지 않습니다 (값을 지어내지 않음).
export function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
  const pct = (x) => `${Math.round(x * 100)}%`;

  // 카드: 제목 · 옆 작은 설명(sub) · 오른쪽 끝(side)
  const card = (title, ...body) => cardX({ title }, ...body);
  const cardX = ({ title, sub, side, cls }, ...body) =>
    el("section", { class: `ui-card${cls ? ` ${cls}` : ""}` },
      el("div", { class: "ln-ch" }, el("h3", { class: "ui-section-title" }, title),
        sub ? el("span", { class: "ln-sub" }, sub) : null, side ? el("span", { class: "ln-side" }, side) : null),
      ...body);
  const big = (n, unit, cls) => el("dd", {}, el("b", { class: cls || "" }, n), el("small", {}, unit));
  const figure = (src, caption, cls) =>
    src ? el("figure", { class: `ln-figure ${cls || ""}` }, el("img", { src, alt: caption }), el("figcaption", {}, caption)) : null;

  // 판정: 큰 숫자(전이 확률 · 기준선 · 차이) + 0–100 자 위 위치
  function headCard(rec, record) {
    const high = rec.risk_label === "전이 의심";
    // 반올림하면 같아 보이는 경우(예: 34.9% vs 35.3%)는 소수 한 자리까지 보임. 차이 · 방향은 반올림 전 값으로
    const raw = rec.p_node_positive * 100, rawCut = rec.threshold * 100;
    const digits = Math.round(raw) === Math.round(rawCut) ? 1 : 0;
    const p = raw.toFixed(digits), cut = rawCut.toFixed(digits), diff = raw - rawCut;
    const meter = el("div", { class: "ln-meter", role: "img", "aria-label": `전이 확률 ${pct(rec.p_node_positive)}, 기준 ${pct(rec.threshold)}` },
      el("div", { class: high ? "fill high" : "fill", style: `width:${pct(rec.p_node_positive)}` }),
      el("div", { class: "cut", style: `left:${pct(rec.threshold)}` }));
    return cardX({ title: "판정", side: badge(rec.risk_label, high ? "danger" : "ok"), cls: "ln-head" },
      el("dl", { class: "ln-kv" },
        el("dt", {}, "전이 확률 (N+)"), big(p, "%", high ? "up" : ""),
        el("dt", {}, "판정 기준선"), big(cut, "%", "k"),
        el("dt", {}, "차이"), el("dd", { class: high ? "up" : "ok" }, `기준선보다 ${Math.abs(diff).toFixed(1)}%p ${diff >= 0 ? "높음" : "낮음"}`)),
      meter,
      el("div", { class: "ln-scale" }, el("span", {}, "0"), el("span", {}, "50"), el("span", {}, "100")),
      el("p", { class: "ui-muted" }, `세로선 = 판정 기준 ${pct(rec.threshold)} (${rec.threshold_rule})`),
      rec.alert ? alertBox(rec.alert) : null,
      el("div", { class: "ln-src" }, el("span", {}, `${rec.patient_id}`), el("span", {}, record.created_at || "")));
  }

  // 판정 결론 문구 (예: "영상 N0이지만 전이 의심: 겨드랑이 초음파 재확인 권고 · …"): 화면의 결론이라 크게.
  // ':' 앞(왜)은 굵게, 뒤(무엇을 할지)는 '·'마다 한 줄씩 (문장이 중간에서 끊기지 않게)
  function alertBox(text) {
    const i = text.indexOf(":");
    const acts = (i < 0 ? text : text.slice(i + 1)).split("·").map((t) => t.trim()).filter(Boolean)
      .map((t) => el("span", { class: "ln-alert-act" }, t));
    const body = i < 0 ? acts : [el("b", {}, text.slice(0, i).trim()), ...acts];
    return el("div", { class: "ui-alert ui-alert-warn ln-alert", role: "note" }, ...body);
  }

  // 판정 근거 (시안 이름은 "근거 비교 리스트"였으나 비교할 값이 없어 바꿈): 이 결과에 실제로 있는 값만 줄로
  function listCard(rec, d, img) {
    const high = rec.risk_label === "전이 의심";
    const st = (text, cls) => el("span", { class: `ln-st ${cls}` }, text);
    const same = Math.round(rec.p_node_positive * 100) === Math.round(rec.threshold * 100);
    const pc = (x) => `${(x * 100).toFixed(same ? 1 : 0)}%`;   // 판정 카드와 같은 자릿수
    const rows = [
      ["모델 판정", `${rec.risk_label} · ${pc(rec.p_node_positive)}`, rec.model_version, st(high ? "N+ 쪽" : "N0 쪽", high ? "s-up" : "s-ok")],
      ["판정 기준선", pc(rec.threshold), rec.threshold_rule, st("고정", "s-in")],
      // 결과 세트(테스트/학습)는 내부 정보라 줄로 보이지 않음. 테스트 세트가 아니면 module.py가 아래 "주의"로 알림
      ["근거 그림", [img.slide && "기여 지도", img.raised && "올린 조각", img.lowered && "내린 조각", img.cells && "핵 윤곽"].filter(Boolean).join(" · ") || "없음",
        "모델 기여도 분석 (생검 H&E)", st(img.slide ? "있음" : "없음", img.slide ? "s-in" : "s-w")],
    ];
    return cardX({ title: "판정 근거", sub: "이 판정에 쓴 값과 출처" },
      el("div", { class: "ln-tw" }, el("table", { class: "ui-table" },
        el("thead", {}, el("tr", {}, ["근거", "결과", "출처", "상태"].map((h) => el("th", {}, h)))),
        el("tbody", {}, rows.map(([a, b, c, s]) => el("tr", {}, el("td", { class: "l" }, a), el("td", {}, b), el("td", { class: "l ln-wrap" }, c), el("td", {}, s)))))),
      ...(d.warnings || []).map((w) => el("p", { class: "ln-note" }, el("b", {}, "주의"), w)));
  }

  function evidenceCard(rec, img) {
    const slide = figure(img.slide, rec.slide_image?.note || "슬라이드", "ln-map");
    const raised = figure(img.raised, "전이 확률을 가장 많이 올린 조각 3장", "ln-raised");
    const lowered = figure(img.lowered, "전이 확률을 가장 많이 내린 조각 3장 (저위험 판정은 이 조각을 꼭 확인)", "ln-lowered");
    const topk = figure(img.topk, rec.topk_note || "AI가 많이 본 조각");
    if (!slide && !raised && !lowered && !topk) {
      return cardX({ title: "모델이 주목한 부위", cls: "ln-wide" }, el("p", { class: "ui-muted" }, "그림 파일이 결과 폴더에 없습니다 (contribution/ 폴더 확인)."));
    }
    // 왼쪽: 기여 지도, 오른쪽: 올린 조각 3장 · 내린 조각 3장을 위아래로 (저위험은 내린 조각이 위)
    const lowRisk = rec.risk_label !== "전이 의심";
    const tiles = el("div", { class: "ln-tiles" }, ...(lowRisk ? [lowered, raised] : [raised, lowered]), topk);
    return cardX({ title: "모델이 주목한 부위", sub: "생검 H&E · 설명용 · 진단 근거 아님", cls: "ln-wide" },
      slide ? el("div", { class: "ln-evidence" }, slide, tiles) : tiles);
  }

  // 핵 윤곽 색 (module2_ln/wsi_pipeline/nuclei.py COLORS, HoVer-Net PanNuke 종류)
  const NUCLEI = [["neo", "종양세포"], ["epi", "정상 상피세포"], ["con", "결합조직 세포"],
    ["inf", "염증세포"], ["dead", "죽은 세포"], ["none", "종류를 정하지 못한 핵"]];
  const nucleusLegend = () => el("ul", { class: "ln-legend", "aria-label": "핵 윤곽 색" },
    NUCLEI.map(([key, name]) => el("li", {}, el("span", { class: `sw ${key}`, "aria-hidden": "true" }), name)));

  function cellCard(cell, img) {
    if (!cell) return null;
    if (!cell.available) return cardX({ title: "AI가 본 곳의 세포 구성", cls: "ln-wide" }, el("p", { class: "ui-muted" }, cell.reason));
    const rows = [
      ["상피 세포 (종양 + 정상 상피)", cell.epithelial, cell.random_epithelial],
      ["결합조직", cell.connective, null],
      ["염증세포", cell.inflammatory, null],
    ].map(([name, v, r]) => el("tr", {}, el("th", {}, name), el("td", {}, pct(v)), el("td", {}, r == null ? "–" : pct(r))));
    // 저위험 예시(시연용으로 몇 명에게만 추가, cell.example)는 원래 규칙 밖이라 그렇다고 밝힘
    const sub = cell.example ? "저위험 예시 · 설명용 · 판정에 쓰지 않음" : "설명용 · 판정에 쓰지 않음";
    return cardX({ title: "AI가 본 곳의 세포 구성", sub, cls: "ln-wide" },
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
    return cardX({ title: "자료 품질", sub: "이 생검 사진으로 판정을 믿을 만한지 보는 값 (확률 계산에는 쓰지 않음)" },
      el("table", { class: "ui-table" }, el("tbody", {},
        el("tr", {}, el("th", {}, "종양 추정 비율"), el("td", {}, `${v(ref.tumor_frac_est, pct)} (백분위 ${v(ref.tumor_frac_rank, pct)})`)),
        el("tr", {}, el("th", {}, "조직 조각 수"), el("td", {}, v(ref.n_patches, String))),
        el("tr", {}, el("th", {}, "잉크 비율"), el("td", {}, v(ref.ink_frac, pct))))),
      // 결과 JSON의 note("참고 정보 · 판정에 쓰지 않음 …")는 위 설명과 겹쳐 화면 문구로 바꿈
      el("p", { class: "ui-muted" }, "종양 비율은 사진 특징으로 추정한 값으로 병리 판독값과 다를 수 있음"));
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
    // 큰 제목은 화면 이름 대신 결론 한 문장 (시안 규칙)
    root.querySelector(".cx-title h1").textContent = rec.risk_label === "전이 의심"
      ? "전이 가능성이 기준선을 넘었습니다" : "전이 가능성이 기준선보다 낮습니다";
    // replaceChildren은 null을 "null" 글자로 넣으므로 없는 카드(세포 구성 없음 등)는 걸러서 넣음
    out.replaceChildren(...[
      el("div", { class: "ln-grid" },
        headCard(rec, record),
        // 오른쪽: 판정 근거와 자료 품질을 나란히 (좁은 화면에서는 위아래)
        el("div", { class: "ln-right" }, listCard(rec, d, img), referenceCard(rec.reference))),
      evidenceCard(rec, img),
      cellCard(rec.cell_composition, img),
      el("div", { class: "ln-foot" },
        el("span", {}, `${rec.disclaimer} · ${rec.model_version}`),
        rec.powered_by ? el("span", {}, rec.powered_by) : null)].filter(Boolean));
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

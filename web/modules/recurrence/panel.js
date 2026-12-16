// 원격 재발 위험 예측 화면 (담당 C). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 결과 모양은 modules/recurrence/module.py run() → data {status, result, image, warnings}
//   status ok          result: 리포트 값 (prob_10y_distant, group, cuts, conditions, clinical_risk, conclusion, top_genes, patient_status, ...)
//   status need_slide  새 환자 (DB에 H&E 특징 · 결과 없음) → 슬라이드 경로를 넣어 ctx.run({ slide })로 분석
//   status no_db       DB 파일 없음
// 배치: 탭 1 원격 재발 예측 (환자 정보 · 확률 | 결과 정리), 탭 2 재발 유전자 분석 (기여 유전자 · 골라 보기, 아래 전체 너비 유전자 그림).
// 결과 정리 = 시안의 "임상 vs 모델" (임상 위험 · Oncotype 검사 대상 · 모델 → 결론). 학습 집단 분포 그림은 결과에 값이 없어 만들지 않습니다.
export function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
  // 화면 나누기: 1 원격 재발 예측 (환자 정보 · 확률 · 결과 정리) / 2 재발 유전자 분석 (기여 유전자 · 유전자 그림)
  const TABS = [["predict", "1. 원격 재발 예측"], ["genes", "2. 재발 유전자 분석"]];
  let tab = "predict";
  const tabBtns = TABS.map(([id, label]) => {
    const b = el("button", { type: "button", class: "rc-tab", role: "tab", "data-tab": id }, label);
    b.addEventListener("click", () => { tab = id; showTab(); });
    return b;
  });
  const tabBar = el("div", { class: "rc-tabs", role: "tablist", hidden: true }, tabBtns);
  root.prepend(tabBar);
  function showTab() {
    tabBtns.forEach((b) => { const on = b.dataset.tab === tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    out.querySelectorAll("[data-pane]").forEach((x) => { x.hidden = x.dataset.pane !== tab; });
  }
  const pct = (x, d = 1) => `${(x * 100).toFixed(d)}%`;
  const signed = (x, d = 2) => `${x >= 0 ? "+" : ""}${x.toFixed(d)}`;
  const TONE = { low: "info", intermediate: "warn", high: "danger" };
  const GROUP_LABEL = { low: "저위험", intermediate: "중간 위험", high: "고위험" };

  // 카드: 제목 · 옆 작은 설명(sub) · 오른쪽 끝(side). num은 예전 번호 자리 (시안에서는 쓰지 않음)
  const card = (num, title, ...body) => cardX({ title }, ...body);
  const cardX = ({ title, sub, side, cls, id }, ...body) =>
    el("section", { class: `ui-card${cls ? ` ${cls}` : ""}`, id },
      el("div", { class: "rc-ch" }, el("h3", { class: "ui-section-title" }, title),
        sub ? el("span", { class: "rc-sub" }, sub) : null, side ? el("span", { class: "rc-side" }, side) : null),
      ...body);
  const src = (...items) => el("div", { class: "rc-src" }, items.filter(Boolean).map((x) => el("span", {}, x)));

  // 저 / 중 / 고 막대 위 위치 (구간마다 같은 폭, 고위험 구간은 10–20%를 그림)
  function position(p, [c1, c2]) {
    const x = p < c1 ? p / c1 : p < c2 ? 1 + (p - c1) / (c2 - c1) : Math.min(2 + (p - c2) / c2, 2.97);
    return `${(x / 3) * 100}%`;
  }

  function probCard(rec, ranAt) {
    const [c1, c2] = rec.cuts;
    const kv = (k, v) => el("div", {}, el("span", {}, k), v);
    return cardX({ title: "10년 원격 재발 확률", side: badge(rec.group_label, TONE[rec.group]), id: "rc-c-prob" },
      el("div", { class: "rc-kv" },
        kv("원격 재발 확률 (10년)", el("b", { class: `rc-kv-prob ${rec.group}` }, pct(rec.prob_10y_distant))),
        kv("위험군", el("b", { class: `rc-kv-group ${rec.group}` }, GROUP_LABEL[rec.group]))),
      el("div", { class: "rc-big" },
        el("span", { class: `rc-prob ${rec.group}` }, (rec.prob_10y_distant * 100).toFixed(1), el("small", {}, "%")),
        el("span", { class: "rc-big-sub" }, `저위험 환자 평균 ${pct(rec.low_risk_mean_prob)}`)),
      el("div", { class: "rc-bar", role: "img", "aria-label": `${pct(rec.prob_10y_distant)}, ${rec.group_label}` },
        el("div", { class: "seg low" }), el("div", { class: "seg intermediate" }), el("div", { class: "seg high" }),
        el("div", { class: "mark", style: `left:${position(rec.prob_10y_distant, rec.cuts)}` }, el("span", {}, pct(rec.prob_10y_distant)))),
      el("div", { class: "rc-bar-labels" },
        el("span", {}, `저 (< ${pct(c1, 0)})`), el("span", {}, `중 (${pct(c1, 0)}–${pct(c2, 0)})`), el("span", {}, `고 (≥ ${pct(c2, 0)})`)),
      ranAt ? el("p", { class: "rc-ran" }, `실행 ${ranAt.slice(0, 19).replace("T", " ")}`) : null);
  }

  // ③ 결과 정리: 임상 위험 · Oncotype 검사 대상 · 모델 예측 → 결론 문장 + Oncotype 결과와 맞을 확률
  const RISK_TONE = { low: "ok", high: "danger" };
  const CONC_TONE = { low: "ok", intermediate: "warn", high: "danger", muted: "neutral" };

  // 결론 문장 중 strong 부분만 굵게
  const strongText = (text, strong) => {
    const i = strong ? text.indexOf(strong) : -1;
    return i < 0 ? [text] : [text.slice(0, i), el("b", {}, strong), text.slice(i + strong.length)];
  };

  function summaryCard(rec) {
    const cr = rec.clinical_risk;
    const oe = rec.oncotype_eligible;
    const cc = rec.conclusion;
    const ag = cc.agreement;
    const oLabel = oe.label.replace(/^Oncotype 검사 (권고 )?/, "");
    const row = (name, sub, value) =>
      el("div", { class: "rc-sum-row" }, el("span", {}, name, sub ? el("span", { class: "ui-muted" }, ` (${sub})`) : null), value);
    // 임상 연구 고위험 기준: 버튼(임상 위험 배지 위)을 누르면 열리고, 열린 창을 누르면 닫힘
    const crit = criteriaBox(cr);
    const critBtn = el("button", { type: "button", class: "rc-crit-btn", "aria-expanded": "false" }, "임상 연구 고위험 기준");
    const toggle = (open) => { crit.hidden = !open; critBtn.setAttribute("aria-expanded", String(open)); };
    critBtn.addEventListener("click", () => toggle(crit.hidden));
    crit.addEventListener("click", () => toggle(false));
    return cardX({ title: "결과 정리", sub: "임상 위험 · Oncotype · 모델", id: "rc-c-cmp" },
      el("div", { class: "rc-sum" },
        row("임상 위험", "MINDACT, 2016 참고",
          el("div", { class: "rc-risk-cell" }, critBtn, badge(cr.label, RISK_TONE[cr.level] || "warn"))),
        crit,
        row("Oncotype 검사", null, badge(oLabel, oe.ok ? "ok" : "neutral")),
        row("모델 (수술 H&E)", null, badge(`${GROUP_LABEL[rec.group]} ${pct(rec.prob_10y_distant)}`, TONE[rec.group]))),
      el("div", { class: "rc-conc-wrap" },
        el("div", { class: `rc-conc ${CONC_TONE[cc.tone]}` },
          el("p", { class: "rc-conc-head" }, cc.headline),
          el("p", { class: "rc-conc-text" }, ...strongText(cc.text, cc.strong))),
        ag ? el("div", { class: "rc-agree", title: ag.source },
          el("span", { class: "rc-agree-label" }, ag.label || "Oncotype 결과와 맞을 확률"),
          el("span", { class: "rc-agree-pct" }, `${ag.pct}%`),
          // 고위험 구간: 비교 기준 = 실제 Oncotype 검사에서 고위험(RS 26–100)이 나온 비율 (TAILORx, Sparano et al. NEJM 2018)
          rec.group === "high" ? el("span", { class: "rc-agree-base" }, "Oncotype DX 검진 시 고위험 약 14–17% (TAILORx, 2018)") : null) : null));
  }

  // MINDACT 임상 위험 (HR+/HER2-, Cardoso et al. NEJM 2016) — 모듈 c2_report.clinical_risk와 같은 기준
  function criteriaBox(cr) {
    const rows = [["림프절 0개", "등급 1 ≤ 3 cm · 등급 2 ≤ 2 cm · 등급 3 ≤ 1 cm", "그 외"],
      ["림프절 1–3개", "등급 1 ≤ 2 cm", "그 외"], ["림프절 4개 이상", "—", "모두"]];
    return el("div", { class: "rc-crit", hidden: true, title: "누르면 닫힘" },
      el("p", { class: "rc-crit-title" }, "임상 연구 고위험 기준 (MINDACT, Cardoso et al. NEJM 2016)"),
      el("table", { class: "ui-table" },
        el("thead", {}, el("tr", {}, el("th", {}, "림프절"), el("th", {}, "임상 저위험"), el("th", {}, "임상 고위험"))),
        el("tbody", {}, rows.map(([n, lo, hi]) => el("tr", {}, el("td", {}, n), el("td", {}, lo), el("td", {}, hi))))),
      el("p", {}, `이 환자: ${cr.stage || "—"} → ${cr.label}`),
      el("p", { class: "ui-muted" }, "크기는 종양 최대 지름(병리), 등급은 조직학적 등급. 크기 · 등급이 없으면 \"확인 필요\". 누르면 닫힙니다."));
  }

  // 재발 점수 기여 Top 10 유전자 (결과 top_genes): 0을 가운데 두고 올림은 오른쪽 빨강, 낮춤은 왼쪽 파랑. 막대 길이 = 기여 절댓값 / 가장 큰 값
  function genesCard(rec) {
    const genes = rec.top_genes || [];
    if (!genes.length) return null;
    const max = Math.max(...genes.map((g) => Math.abs(g.contribution))) || 1;
    const n = (rec.genes || []).length;
    return cardX({ title: `재발 점수 기여 Top ${genes.length} 유전자`, sub: n ? `${n}개 중` : "", id: "rc-c-gene" },
      el("div", { class: "rc-gene-body" },
        el("div", {},
          el("div", { class: "rc-lg" }, el("span", {}, el("i", { class: "a" }), "점수를 올림"), el("span", {}, el("i", { class: "b" }), "점수를 낮춤")),
          el("div", { class: "rc-top" }, genes.map((g) => topRow(g, max))),
          src("유전자별 기여 = 발현 차이 × 가중치 (점수 SD 단위)")),
        genePicker(rec, max)));
  }

  // Top 10 한 줄: 이름 (type) · 왼쪽 칸(낮춤) | 오른쪽 칸(올림), 막대 끝에 값
  function topRow(g, max) {
    const f = Math.min(1, Math.abs(g.contribution) / max).toFixed(3);   // 값 글자 자리(52px)를 뺀 칸 안에서 비례
    const bar = el("span", { class: "rc-top-bar" }, el("em", { style: `width:calc((100% - 52px) * ${f})` }), el("b", { class: "num" }, signed(g.contribution, 3)));
    return el("div", { class: "rc-top-row" },
      el("span", { class: "rc-top-name", title: `${g.role} 유전자` }, g.gene, el("small", {}, ` (${g.type})`)),
      el("span", { class: "rc-top-neg" }, g.contribution < 0 ? bar : null),
      el("span", { class: "rc-top-pos" }, g.contribution > 0 ? bar : null));
  }

  // 유전자 한 줄: 이름 · 막대(max 기준, 넘으면 끝까지) · 올림/낮춤 점수, 아래 type · 역할
  function geneRow(g, max) {
    return el("div", { class: "rc-gb" }, el("span", { title: g.type }, g.gene),
      el("i", {}, el("em", { class: g.contribution < 0 ? "neg" : "", style: `width:${Math.min(100, Math.round((Math.abs(g.contribution) / max) * 100))}%` })),
      el("b", { class: `num ${g.contribution > 0 ? "rc-up" : "rc-down"}` },
        `${g.contribution > 0 ? "▲ 점수 올림" : "▼ 점수 낮춤"} ${signed(g.contribution, 3)}`),
      el("div", { class: "rc-gb-meta" }, el("span", { class: "rc-type" }, g.type),
        el("span", { class: `rc-role ${g.role === "재발 위험" ? "risk" : "safe"}` }, `${g.role} 유전자`)));
  }

  // 유전자 골라 보기: type → 그 type의 유전자(기여 큰 순) → 기여도 · 발현 차이 · 순위
  function genePicker(rec, max) {
    const all = rec.genes || [];
    if (!all.length) return null;
    const types = [...new Set(all.map((g) => g.type))];
    const tSel = el("select", { "aria-label": "유전자 type" },
      types.map((t) => el("option", { value: t }, `${t} (${all.filter((g) => g.type === t).length}개)`)));
    const gSel = el("select", { "aria-label": "유전자" });
    const box = el("div", { class: "rc-pick-out" });
    const show = () => {
      const g = all.find((x) => x.gene === gSel.value);
      const ts = rec.type_contribution[g.type];
      box.replaceChildren(geneRow(g, max),
        el("p", { class: "ui-muted" }, `발현 차이 ${signed(g.dz)} SD (저위험 환자 평균 대비) · 기여 큰 순 ${all.length}개 중 ${g.rank}위`
          + (ts != null ? ` · ${g.type} type 기여 합 ${signed(ts, 3)}` : "")));
    };
    const fill = () => {
      gSel.replaceChildren(...all.filter((g) => g.type === tSel.value).map((g) => el("option", { value: g.gene }, `${g.gene} (${signed(g.contribution, 3)})`)));
      show();
    };
    tSel.addEventListener("change", fill);
    gSel.addEventListener("change", show);
    fill();
    return el("div", { class: "rc-pick" }, el("p", { class: "rc-pick-title" }, "유전자 골라 보기"),
      el("div", { class: "rc-pick-row" }, tSel, gSel), box);
  }

  function infoCard(rec) {
    const p = ctx.patient || {};
    const SEX = { female: "여", male: "남" };
    const rows = [["가명 ID", p.id], ["성별", SEX[p.sex] || p.sex], ["나이", p.age != null ? `${p.age}세` : null],
      ["조직형", p.histology], ["병기", rec.clinical_risk?.stage], ["아형", p.subtype], ["슬라이드", rec.patient_status.slide_id],
      ["Oncotype 검사", badge(rec.oncotype_eligible.label.replace(/^Oncotype 검사 /, ""), rec.oncotype_eligible.ok ? "ok" : "neutral")]]
      .map(([k, v]) => [k, v ?? "—"]);
    return cardX({ title: "환자 정보" },
      el("dl", { class: "rc-info" }, rows.filter(([, v]) => v).flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])));
  }

  // 그림 크게 보기: 화면을 덮는 창에 크게(최소 1800px) 띄우고 마우스 휠로 내려 봄 (Shift+휠은 옆으로). 그림을 누르면 창 너비에 맞춤 ↔ 크게, Esc · ✕ · 바깥 클릭으로 닫음
  function openViewer(src, alt) {
    const img = el("img", { src, alt, class: "rc-viewer-img", title: "누르면 창 너비에 맞춤 / 크게" });
    img.addEventListener("click", () => img.classList.toggle("fit"));
    const close = el("button", { class: "ui-btn rc-viewer-close", type: "button", "aria-label": "닫기" }, "✕ 닫기");
    const dlg = el("dialog", { class: "rc-viewer" },
      el("div", { class: "rc-viewer-bar" }, el("span", {}, "마우스 휠로 내려 보기 · Shift+휠로 옆으로 · 그림을 누르면 창에 맞춤"), close),
      el("div", { class: "rc-viewer-body" }, img));
    close.addEventListener("click", () => dlg.close());
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("close", () => dlg.remove());
    root.append(dlg);
    dlg.showModal();
  }

  function figureCard(src) {
    if (!src) return cardX({ title: "유전자 설명 그림", cls: "rc-wide" }, el("p", { class: "ui-muted" }, "그림 파일이 결과 폴더에 없습니다."));
    const alt = "유전자 type별 발현 차이 · 가중치 · 재발 점수 기여";
    const img = el("img", { src, alt, class: "rc-zoomable", title: "눌러서 크게 보기" });
    img.addEventListener("click", () => openViewer(src, alt));
    return cardX({ title: "유전자 설명 그림", sub: "누르면 크게", cls: "rc-wide" },
      el("figure", { class: "rc-figure" }, img));
  }

  // 새 환자: 수술 H&E 슬라이드를 고르거나 끌어 놓음 → 서버에 올림(ctx.upload) → 특징 추출(GPU, 약 5분) → DB 저장 → 결과
  // .mrxs · .vms는 파일 여러 개(폴더)로 된 형식이라 올릴 수 없어 서버 경로로 넣는다
  const ONE_FILE = [".svs", ".ndpi", ".tif", ".tiff", ".scn", ".bif"];
  const ext = (name) => (name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  const size = (n) => (n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB` : `${(n / 1024 ** 2).toFixed(1)} MB`);

  function slideCard(d) {
    let chosen = null;
    const picker = el("input", { type: "file", accept: ONE_FILE.join(","), hidden: true });
    const findBtn = el("button", { class: "ui-btn", type: "button" }, "파일 찾기…");
    const fileLine = el("p", { class: "rc-drop-file" }, "선택한 파일 없음");
    const drop = el("div", { class: "rc-drop", tabindex: "0", role: "button", "aria-label": "H&E 슬라이드 파일 끌어 놓기 또는 찾기" },
      el("div", { class: "rc-drop-icon", "aria-hidden": "true" }, "⇪"),
      el("p", { class: "rc-drop-main" }, "H&E 슬라이드 파일을 여기로 끌어 놓거나"),
      findBtn, fileLine,
      el("p", { class: "ui-muted" }, `한 파일 형식: ${ONE_FILE.join(" ")} (사진 · PNG · JPG는 배율 정보가 없어 쓸 수 없음)`));
    const startBtn = el("button", { class: "ui-btn ui-btn-primary", type: "button", disabled: true }, "H&E 분석 시작");
    // 분석 가능: 예상 시간 (GPU 약 5분 / GPU 없으면 몇 시간), 불가능: 이유
    const cpu = d.extract_device === "cpu";
    const why = el("p", { class: d.extract_ready ? (cpu ? "rc-why warn" : "rc-why") : "rc-why bad" },
      d.extract_ready ? `파일을 고르면 시작할 수 있습니다 · ${d.extract_note}` : `이 컴퓨터에서는 분석할 수 없음: ${d.extract_note}`);
    const waiting = cpu ? `H&E 특징 추출 · 분석 중… (${d.extract_note}. 창을 닫지 마세요)`
      : "H&E 특징 추출 · 분석 중… (GPU 약 5분, 창을 닫지 마세요)";

    function choose(file) {
      if (!file) return;
      const e = ext(file.name);
      if (!ONE_FILE.includes(e)) {
        chosen = null;
        fileLine.textContent = [".mrxs", ".vms"].includes(e)
          ? `${file.name}: 파일 여러 개로 된 형식이라 올릴 수 없음 → 아래 "서버에 있는 파일 경로로 넣기"`
          : `${file.name}: 전체 슬라이드 파일(${ONE_FILE.join(" ")})이 아님`;
        fileLine.className = "rc-drop-file bad";
      } else {
        chosen = file;
        fileLine.textContent = `${file.name} · ${size(file.size)}`;
        fileLine.className = "rc-drop-file ok";
      }
      startBtn.disabled = !(chosen && d.extract_ready);
    }

    findBtn.addEventListener("click", (e) => { e.stopPropagation(); picker.click(); });
    drop.addEventListener("click", () => picker.click());
    drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); picker.click(); } });
    picker.addEventListener("change", () => choose(picker.files[0]));
    for (const t of ["dragenter", "dragover"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); });
    for (const t of ["dragleave", "drop"]) drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); });
    drop.addEventListener("drop", (e) => choose(e.dataTransfer.files[0]));

    startBtn.addEventListener("click", async () => {
      if (!chosen) return;
      out.replaceChildren(el("p", { class: "ui-muted" }, `${chosen.name} 올리는 중… 0%`));
      try {
        const up = await ctx.upload(chosen, (f) => { out.firstChild.textContent = `${chosen.name} 올리는 중… ${Math.round(f * 100)}%`; });
        runNow({ slide: up.path, uploaded: true }, waiting);
      } catch (err) {
        ctx.ui.renderError(out, err);
      }
    });

    // 앱 서버 컴퓨터에 이미 있는 파일 (.mrxs처럼 폴더째인 형식, 또는 큰 파일을 다시 올리지 않을 때)
    const pathInput = el("input", { class: "rc-input", type: "text", placeholder: "예: D:\\slides\\229.mrxs  또는  /home/사용자/slides/229.mrxs",
      "aria-label": "서버 컴퓨터의 H&E 슬라이드 경로" });
    const pathBtn = el("button", { class: "ui-btn", type: "button", disabled: !d.extract_ready }, "이 경로로 분석");
    pathBtn.addEventListener("click", () => {
      const slide = pathInput.value.trim();
      if (!slide) return pathInput.focus();
      runNow({ slide }, waiting);
    });

    return card(null, "새 환자 · H&E 슬라이드 넣기",
      el("p", {}, d.reason),
      drop, picker,
      el("div", { class: "rc-start" }, startBtn, why),
      // 파일 경로로 넣기: 입력칸은 늘 보이고, 사용법은 처음에 펼쳐져 있다가 "사용법"을 누르면 접힘
      el("div", { class: "rc-path" },
        el("p", { class: "rc-path-title" }, "파일 경로로 넣기 (.mrxs 등)"),
        el("div", { class: "rc-input-row" }, pathInput, pathBtn),
        el("details", { class: "rc-help", open: true }, el("summary", {}, "사용법"),
          el("ol", { class: "rc-howto" },
            el("li", {}, el("b", {}, "언제 쓰나: "), ".mrxs처럼 파일 여러 개(.mrxs 파일 + 같은 이름 폴더)로 된 슬라이드, "
              + "또는 수 GB 파일을 다시 올리지 않고 바로 분석할 때."),
            el("li", {}, el("b", {}, "어느 컴퓨터 기준인가: "), "이 화면의 서버(python -m server.app)를 켠 컴퓨터입니다. "
              + "내 PC에서 켰으면 내 PC 경로, GPU 서버에서 켰으면 GPU 서버 경로(/home/…)를 적습니다."),
            el("li", {}, el("b", {}, "경로 복사 (Windows): "), "파일 탐색기에서 슬라이드 파일을 오른쪽 클릭 → ",
              el("b", {}, "경로로 복사"), " (또는 Ctrl+Shift+C) → 위 칸에 붙여넣기. 앞뒤 따옴표는 그대로 둬도 됩니다."),
            el("li", {}, el("b", {}, ".mrxs: "), ".mrxs 파일의 경로를 적습니다. 같은 폴더에 같은 이름의 데이터 폴더(예: 229.mrxs 옆 229/)가 있어야 합니다."),
            el("li", {}, el("b", {}, "확인: "), "\"이 경로로 분석\"을 누르면 파일이 있는지 · 형식이 맞는지 먼저 확인하고, 틀리면 이유가 바로 나옵니다.")))),
      el("p", { class: "ui-muted" }, "특징 추출은 GPU에서 약 5분. 한 번 넣으면 DB에 남아 다음부터는 바로 보입니다."));
  }

  function statusBadge(st) {
    return badge(st.label, st.kind === "existing" ? "info" : st.kind === "new" ? "ok" : "warn");
  }

  function render(record) {
    const d = record.data || {};
    out.hidden = false;
    tabBar.hidden = d.status !== "ok";
    if (d.status === "need_slide") {
      out.replaceChildren(
        el("section", { class: "ui-card rc-head" }, el("div", { class: "ui-row" }, statusBadge(d.patient_status))),
        slideCard(d));
      return;
    }
    if (d.status !== "ok") {
      out.replaceChildren(el("section", { class: "ui-card" },
        el("h3", { class: "ui-section-title" }, record.summary),
        el("div", { class: "ui-alert ui-alert-warn" }, d.reason || "결과를 불러오지 못했습니다")));
      return;
    }
    const rec = d.result;
    // 큰 제목은 화면 이름 대신 결론 한 문장 (시안 규칙)
    root.querySelector(".cx-title h1").textContent = `10년 원격 재발 확률 ${pct(rec.prob_10y_distant)} · ${rec.group_label.split(" (")[0]}입니다`;
    out.replaceChildren(
      ...(rec.patient_status.kind === "existing" ? [] : [el("div", { class: "rc-status" }, statusBadge(rec.patient_status))]),
      ...(d.warnings || []).map((w) => el("div", { class: "ui-alert ui-alert-warn" }, w)),
      el("div", { class: "rc-grid", "data-pane": "predict" },
        el("div", { class: "rc-col" }, infoCard(rec), probCard(rec, record.created_at)),
        summaryCard(rec)),
      el("div", { class: "rc-col", "data-pane": "genes" }, genesCard(rec), figureCard(d.image)));
    showTab();
  }

  async function runNow(inputs, waiting = "DB에서 불러오는 중…") {
    out.hidden = false;
    out.replaceChildren(el("p", { class: "ui-muted" }, waiting));
    try {
      render(await ctx.run(inputs));
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  }

  root.querySelector('[data-action="run"]').addEventListener("click", () => runNow());
  // 열면 바로 DB에서 읽음 → 기존 환자(결과 있음)인지 새 환자(H&E 필요)인지 곧바로 보임
  runNow();
}

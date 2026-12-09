// 원격 재발 위험 예측 화면 (담당 C). mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 결과 모양은 modules/recurrence/module.py run() → data {status, result, image, warnings}
//   status ok          result: 리포트 값 (prob_10y_distant, group, cuts, conditions, clinical_risk, conclusion, top_genes, patient_status, ...)
//   status need_slide  새 환자 (DB에 H&E 특징 · 결과 없음) → 슬라이드 경로를 넣어 ctx.run({ slide })로 분석
//   status no_db       DB 파일 없음
// 배치는 시안 web/design/recurrence.html: 위 세 칸(확률 · 결과 정리 · 실행 조건), 아래 넓게 유전자 그림 + 기여 유전자 · 환자 정보.
// 결과 정리 = 시안의 "임상 vs 모델" (임상 위험 · Oncotype 검사 대상 · 모델 → 결론). 학습 집단 분포 그림은 결과에 값이 없어 만들지 않습니다.
export function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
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

  function conditionsCard(rec) {
    const all = rec.conditions.every((c) => c.ok);
    return cardX({ title: "실행 조건", side: badge(all ? "모두 충족" : "확인 필요", all ? "ok" : "warn") },
      el("ul", { class: "rc-checks" }, rec.conditions.map((c) =>
        el("li", { class: c.ok ? "ok" : "bad" }, el("span", { class: "rc-ck", "aria-hidden": "true" }, c.ok ? "✓" : "✗"), c.label))),
      el("p", { class: "rc-note i" }, el("b", {}, "읽는 법"), rec.disclaimer));
  }

  function probCard(rec) {
    const [c1, c2] = rec.cuts;
    return cardX({ title: "10년 원격 재발 확률", side: badge(rec.group_label, TONE[rec.group]), id: "rc-c-prob" },
      el("p", { class: "ui-muted" }, "수술 후 10년 안에 먼 장기(뼈 · 폐 · 간 · 뇌 등)로 전이될 확률"),
      el("div", { class: "rc-big" },
        el("span", { class: `rc-prob ${rec.group}` }, (rec.prob_10y_distant * 100).toFixed(1), el("small", {}, "%")),
        el("span", { class: "rc-big-sub" }, `저위험 환자 평균 ${pct(rec.low_risk_mean_prob)}`)),
      el("div", { class: "rc-bar", role: "img", "aria-label": `${pct(rec.prob_10y_distant)}, ${rec.group_label}` },
        el("div", { class: "seg low" }), el("div", { class: "seg intermediate" }), el("div", { class: "seg high" }),
        el("div", { class: "mark", style: `left:${position(rec.prob_10y_distant, rec.cuts)}` }, el("span", {}, pct(rec.prob_10y_distant)))),
      el("div", { class: "rc-bar-labels" },
        el("span", {}, `저 (< ${pct(c1, 0)})`), el("span", {}, `중 (${pct(c1, 0)}–${pct(c2, 0)})`), el("span", {}, `고 (≥ ${pct(c2, 0)})`)),
      src(`${rec.model.name} · ${rec.model.encoder}`, rec.basis));
  }

  // ③ 결과 정리: 임상 위험 · Oncotype 검사 대상 · 모델 예측 → 결론 문장 + Oncotype 결과와 맞을 확률 + 기여 유전자 Top 5
  const RISK_TONE = { low: "ok", high: "danger" };
  const CONC_TONE = { low: "ok", intermediate: "warn", high: "danger", muted: "neutral" };

  function summaryCard(rec) {
    const cr = rec.clinical_risk;
    const oe = rec.oncotype_eligible;
    const cc = rec.conclusion;
    const ag = cc.agreement;
    const oLabel = oe.label.replace(/^Oncotype 검사 (권고 )?/, "");
    const row = (name, sub, value) =>
      el("div", { class: "rc-sum-row" }, el("span", {}, name, sub ? el("span", { class: "ui-muted" }, ` (${sub})`) : null), value);
    const genes = rec.top_genes.slice(0, 5);
    return cardX({ title: "결과 정리", sub: "임상 위험 · Oncotype · 모델", id: "rc-c-cmp" },
      el("div", { class: "rc-sum" },
        row("임상 위험", cr.stage, badge(cr.label, RISK_TONE[cr.level] || "warn")),
        row("Oncotype 검사", null, badge(oLabel, oe.ok ? "ok" : "neutral")),
        row("모델 (수술 H&E)", "10년 원격 재발", badge(`${GROUP_LABEL[rec.group]} ${pct(rec.prob_10y_distant)}`, TONE[rec.group]))),
      el("div", { class: "rc-conc-wrap" },
        el("div", { class: `rc-conc ${CONC_TONE[cc.tone]}` },
          el("p", { class: "rc-conc-head" }, cc.headline),
          el("p", { class: "rc-conc-text" }, cc.text)),
        ag ? el("div", { class: "rc-agree", title: ag.source },
          el("span", { class: "rc-agree-label" }, "Oncotype 결과와 맞을 확률"),
          el("span", { class: "rc-agree-pct" }, `${ag.pct}%`),
          el("span", { class: "ui-muted" }, `같은 구간 TCGA ${ag.n}명 중 ${ag.k}명이 ${ag.side}`)) : null),
      // 임상 위험과 모델이 반대일 때만: 왜 다른지 · 같은 경우의 실제 비율 · 이 환자의 근거
      cc.discordance ? el("div", { class: "rc-disc" },
        el("p", { class: "rc-disc-title" }, cc.discordance.title),
        el("ul", {}, ...cc.discordance.points.map((t) => el("li", {}, t))),
        el("p", { class: "ui-muted" }, cc.discordance.note)) : null,
      el("div", {},
        el("p", { class: "rc-sum-sub" }, "점수에 크게 기여한 유전자 Top 5"),
        el("ol", { class: "rc-top5" }, ...genes.map((g) =>
          el("li", {},
            el("b", {}, g.gene),
            el("span", { class: "rc-type" }, g.type),
            el("span", { class: `rc-role ${g.role === "재발 위험" ? "risk" : "safe"}` }, `${g.role} 유전자`),
            el("span", { class: g.contribution > 0 ? "rc-up" : "rc-down" },
              `${g.contribution > 0 ? "▲ 점수 올림" : "▼ 점수 낮춤"} ${signed(g.contribution, 3)}`))))),
      ag ? el("p", { class: "ui-muted" }, `맞을 확률: ${ag.source}. 참고값이며 실제 Oncotype 결과를 대신하지 않습니다.`) : null);
  }

  // 점수에 크게 기여한 유전자 (결과 top_genes, 기여 절댓값이 가장 큰 것 기준으로 막대 길이)
  function genesCard(rec) {
    const genes = (rec.top_genes || []).slice(0, 6);
    if (!genes.length) return null;
    const max = Math.max(...genes.map((g) => Math.abs(g.contribution))) || 1;
    return cardX({ title: "점수에 크게 기여한 유전자", sub: `상위 ${genes.length}개`, id: "rc-c-gene" },
      el("div", { class: "rc-genes" }, genes.map((g) =>
        el("div", { class: "rc-gb" }, el("span", { title: g.type }, g.gene),
          el("i", {}, el("em", { class: g.contribution < 0 ? "neg" : "", style: `width:${Math.round((Math.abs(g.contribution) / max) * 100)}%` })),
          el("b", { class: "num" }, signed(g.contribution, 3))))),
      el("div", { class: "rc-lg" }, el("span", {}, el("i", { class: "a" }), "점수를 올림"), el("span", {}, el("i", { class: "b" }), "점수를 낮춤")),
      src("유전자별 기여 = 발현 차이 × 가중치", `${rec.model.name}`));
  }

  function infoCard(rec) {
    const st = rec.patient_status;
    const rows = [["환자", rec.title], ["구분", st.kind === "existing" ? null : st.label], ["슬라이드", st.slide_id], ["DB 저장", st.saved_at], ["값의 근거", rec.note || rec.basis]];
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
      el("div", { class: "rc-status" }, rec.patient_status.kind === "existing" ? null : statusBadge(rec.patient_status),
        el("span", { class: "ui-muted" }, record.created_at || "")),
      ...(d.warnings || []).map((w) => el("div", { class: "ui-alert ui-alert-warn" }, w)),
      el("div", { class: "rc-grid" },
        probCard(rec), summaryCard(rec), conditionsCard(rec),
        figureCard(d.image), el("div", { class: "rc-col" }, genesCard(rec), infoCard(rec))));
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

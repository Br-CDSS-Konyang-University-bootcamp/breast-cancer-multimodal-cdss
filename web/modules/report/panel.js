// 통합 리포트 화면. mount(root, ctx)만 지키면 안쪽은 자유롭게 바꿔도 됩니다 (web/README.md).
// 서버 report.run()이 만든 data.sections(모듈마다 한 칸)를 그대로 그립니다. 문장은 modules/report/module.py에서 만듭니다.
// 배치는 시안 web/design/report.html: 맨 위 "확인 필요"(data.checks, 없으면 숨김), 모듈마다 요약 칸(상태 · 결론 한 줄),
// 환자 정보, 아래 모듈별 자세한 칸.
// 시안의 S6/S3 탭 · LLM 요약 · 리포트 이력은 아직 결과에 없어 만들지 않습니다.
const STATE_LABEL = { ok: null, no_result: "결과 없음", not_run: "실행 전", off: "해당 없음" };
const DIGEST_NOTE = "각 모듈 결과를 모은 것이며, 진단이나 치료 결정이 아닙니다.";
const TONE = { danger: "#c94545", warn: "#a86d14", ok: "#2f8f57", info: "#2f5bd6", neutral: "#7d8699" };

const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// PDF용 문서: 리포트만 담은 새 창을 만들고 브라우저 인쇄(→ "PDF로 저장")를 엽니다. 서버 · 추가 프로그램 없이 됨
// 그림은 data URI라 그대로 들어가고, 창 제목이 저장할 때 기본 파일 이름이 됩니다.
function printHtml(result) {
  const d = result.data || {};
  const p = d.patient || {};
  const when = d.generated_at || result.created_at || "";
  const patientLine = [p.id, p.source, p.age != null ? `${p.age}세` : null, p.histology, p.subtype, p.stage_label].filter(Boolean).join(" · ");
  const list = (items) => items && items.length ? `<ul>${items.filter(Boolean).map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : "";
  // 해당 없음(꺼진 모듈)은 PDF 모듈별 결과에도 넣지 않음 (위 요약 칸에 이미 보임)
  const sections = (d.sections || []).filter((s) => s.state !== "off").map((s) => {
    const off = s.state !== "ok";
    const label = off ? (STATE_LABEL[s.state] || s.state) : s.headline;
    const color = off ? TONE.neutral : (TONE[s.tone] || TONE.neutral);
    const fig = s.image && s.image.uri
      ? `<figure><img src="${s.image.uri}" alt=""><figcaption>${[].concat(s.image.caption || []).map((t) => `<div>${esc(t)}</div>`).join("")}</figcaption></figure>` : "";
    return `<section class="${off ? "off" : ""}" style="border-left-color:${color}">
      <h2>${esc(s.title)} <span class="badge" style="color:${color};border-color:${color}">${esc(label)}</span></h2>
      <div class="${fig ? "grid" : ""}"><div>
        ${off ? `<p class="muted">${esc(s.headline)}</p>` : ""}${list(s.lines)}
        ${s.cautions && s.cautions.length ? `<div class="caution"><b>주의</b>${list(s.cautions)}</div>` : ""}
        ${s.source ? `<p class="source">출처 · ${esc(s.source)}</p>` : ""}
      </div>${fig}</div></section>`;
  }).join("");
  const checks = (d.checks || []).length
    ? `<div class="check"><b>확인 필요 ${d.checks.length}건</b><ul>${d.checks.map((c) => `<li><b>${esc(c.title)}</b> · ${esc(c.text)}</li>`).join("")}</ul></div>` : "";
  const digest = (d.digest || []).length
    ? `<div class="digest"><b>결과 요약</b><ul>${d.digest.map((x) => `<li><b>${esc(x.label)}</b> · ${esc(x.text)}${x.note ? `<div class="dnote">→ 모듈 안내: ${esc(x.note)}</div>` : ""}</li>`).join("")}</ul><p class="dfoot">${DIGEST_NOTE}</p></div>` : "";
  const title = `통합리포트_${p.id || "환자"}_${when.slice(0, 10)}`;
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${esc(title)}</title><style>
    @page { size: A4; margin: 14mm 12mm; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: "Pretendard", "Noto Sans KR", "Malgun Gothic", sans-serif; font-size: 10.5pt; line-height: 1.5; color: #1a2233;
           -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    header { border-bottom: 2px solid #0e1d44; padding-bottom: 6px; margin-bottom: 10px; }
    header h1 { margin: 0; font-size: 17pt; }
    header .patient { margin: 2px 0 0; font-weight: 700; }
    .muted, header .when { color: #7d8699; font-size: 9pt; margin: 0; }
    section { border: 1px solid #e3e7ee; border-left: 4px solid; border-radius: 4px; padding: 8px 12px; margin-bottom: 8px; break-inside: avoid; }
    section.off { background: #f5f7fb; padding: 6px 12px; }
    h2 { margin: 0 0 4px; font-size: 12pt; }
    .badge { font-size: 9pt; font-weight: 700; border: 1px solid; border-radius: 4px; padding: 0 6px; margin-left: 6px; }
    ul { margin: 2px 0; padding-left: 16px; }
    .caution { background: #fbf1df; border-radius: 4px; padding: 4px 8px; margin-top: 4px; font-size: 9pt; color: #465065; }
    .source { margin: 4px 0 0; font-size: 8pt; color: #7d8699; word-break: break-all; }
    .grid { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 14px; align-items: start; }
    figure { margin: 0; max-width: 55mm; }
    figure img { max-width: 100%; max-height: 70mm; display: block; border: 1px solid #e3e7ee; }
    figcaption { font-size: 8pt; color: #465065; margin-top: 3px; }
    .check { border: 1px solid #efc7c7; border-left: 4px solid #c94545; background: #fbeaea; border-radius: 4px; padding: 6px 12px; margin-bottom: 8px; break-inside: avoid; }
    .check > b { color: #c94545; }
    .digest { border: 1px solid #e3e7ee; border-left: 4px solid #0e1d44; border-radius: 4px; padding: 6px 12px; margin-bottom: 8px; break-inside: avoid; }
    .digest > b { font-size: 12pt; }
    .dnote { color: #465065; font-size: 9pt; margin-left: 2px; }
    .dfoot { margin: 4px 0 0; font-size: 8pt; color: #7d8699; }
    footer { margin-top: 10px; padding: 6px 10px; background: #fbf1df; border-left: 4px solid #a86d14; font-size: 9pt; }
  </style></head><body>
    <header><h1>통합 리포트</h1><p class="patient">${esc(patientLine)}</p><p class="when">만든 시각 ${esc(when)}</p></header>
    ${checks}${digest}${sections}
    <footer><b>연구용 참고 정보</b> · 진단이나 처방을 대체하지 않습니다. 최종 판단은 의료진이 합니다.</footer>
  </body></html>`;
}

export async function mount(root, ctx) {
  const { el, badge } = ctx.ui;
  const out = root.querySelector('[data-slot="result"]');
  const pdfBtn = root.querySelector('[data-action="pdf"]');
  let last = null;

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

  // 위 요약 칸: 모듈마다 상태 배지 · 결론 한 줄 · 첫 문장 · 출처
  function kpiCard(s, i) {
    const muted = s.state !== "ok";
    return el("section", { class: `ui-card rp-kpi${muted ? " rp-muted" : ""} rp-tone-${muted ? "neutral" : s.tone}` },
      el("div", { class: "rp-kpi-head" }, el("span", { class: "rp-n" }, String(i + 1)), el("h3", {}, s.title),
        el("span", { class: "rp-side" }, muted ? badge(STATE_LABEL[s.state] || s.state) : badge(s.tone === "danger" ? "주의" : "결과", s.tone))),
      el("p", { class: "rp-kpi-main" }, s.headline),
      !muted && s.lines.length ? el("p", { class: "rp-kpi-sub" }, s.lines[0]) : null,
      el("div", { class: "rp-src" }, el("span", {}, s.created_at ? s.created_at.replace("T", " ").slice(0, 16) : (STATE_LABEL[s.state] || "결과 없음")),
        s.state !== "off" ? el("a", { href: "#", "data-go": s.module }, "자세히") : null));
  }

  // 결과 요약: 서버 report.run()의 data.digest를 줄마다 (환자 → 모듈 결론 → 해당 없음 · 결과 없음 → 확인할 것)
  function digestCard(list) {
    if (!list || !list.length) return null;
    return el("section", { class: "ui-card rp-digest" },
      el("h3", { class: "ui-section-title" }, "결과 요약"),
      el("ul", { class: "rp-digest-list" }, list.map((x) =>
        el("li", { class: `rp-tone-${x.tone}` }, el("b", {}, x.label),
          el("div", {}, el("span", {}, x.text), x.note ? el("div", { class: "rp-dnote" }, `→ 모듈 안내: ${x.note}`) : null)))),
      el("p", { class: "rp-dfoot" }, DIGEST_NOTE));
  }

  function infoCard(p, when) {
    const rows = [["가명 ID", p.id], ["출처", p.source], ["나이", p.age != null ? `${p.age}세` : null], ["조직형", p.histology],
      ["아형", p.subtype], ["현재 단계", p.stage_label], ["만든 시각", when]].filter(([, v]) => v);
    return el("section", { class: "ui-card" },
      el("div", { class: "rp-kpi-head" }, el("h3", { class: "ui-section-title" }, "환자 정보")),
      el("dl", { class: "rp-info" }, rows.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])));
  }

  // 맨 위 "확인 필요": 이 환자 자료에서 볼 것만 (서버 report.run()의 data.checks). 없으면 칸을 만들지 않음
  function checkCard(list) {
    if (!list || !list.length) return null;
    return el("section", { class: "ui-card rp-check" },
      el("h3", { class: "ui-section-title" }, `확인 필요 ${list.length}건`),
      el("ul", { class: "rp-check-list" }, list.map((c) =>
        el("li", {}, el("b", {}, c.title), el("span", {}, c.text),
          c.module !== "patient" ? el("a", { href: "#", "data-go": c.module }, "자세히") : null))));
  }

  function render(result) {
    const d = result.data || {};
    if (!Array.isArray(d.sections)) {
      ctx.ui.renderResult(out, result);
      return;
    }
    last = result;
    pdfBtn.disabled = false;
    pdfBtn.title = "브라우저 인쇄 창에서 대상(프린터)을 'PDF로 저장'으로 고르세요";
    out.hidden = false;
    const when = d.generated_at || result.created_at || "-";
    const done = d.sections.filter((s) => s.state === "ok").length;
    root.querySelector(".cx-title .cx-mod").textContent = `R · 생성 ${when.replace("T", " ").slice(0, 16)} · 결과 ${done}건`;
    // 해당 없음(꺼진 모듈)은 아래 모듈별 결과에 그리지 않음: 위 요약 칸에 이미 보이고 스크롤만 늘어남 (2026-12-11)
    const details = d.sections.filter((s) => s.state !== "off").map(sectionCard);
    // replaceChildren은 null을 "null" 글자로 넣으므로 없는 칸은 걸러서 넣음
    out.replaceChildren(...[
      checkCard(d.checks),
      el("div", { class: "rp-kpis" }, d.sections.map(kpiCard)),
      d.patient ? infoCard(d.patient, when) : null,
      digestCard(d.digest),
      el("h2", { class: "rp-h2" }, "모듈별 결과"),
      ...details].filter(Boolean));
    // 요약 칸의 "자세히"를 누르면 아래 그 모듈 칸으로
    for (const a of out.querySelectorAll("[data-go]")) {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        out.querySelector(`[data-section="${a.dataset.go}"]`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    }
  }

  // 저장된 리포트가 있으면 바로 그림 (앞 모듈 실행 목록은 요약 칸에 들어 있어 따로 표로 그리지 않음)
  async function showSaved() {
    try {
      const all = await ctx.results();
      if (all.report) render(all.report);
    } catch (err) {
      out.hidden = false;
      ctx.ui.renderError(out, err);
    }
  }

  root.querySelector('[data-action="run"]').addEventListener("click", async () => {
    out.hidden = false;
    out.replaceChildren(el("p", { class: "ui-muted" }, "만드는 중…"));
    try {
      render(await ctx.run());
    } catch (err) {
      ctx.ui.renderError(out, err);
    }
  });

  pdfBtn.addEventListener("click", () => {
    if (!last) return;
    const win = window.open("", "_blank");
    if (!win) {
      ctx.ui.renderError(out, new Error("새 창이 막혔습니다. 브라우저 주소창 오른쪽에서 팝업을 허용해 주세요."));
      return;
    }
    win.document.open();
    win.document.write(printHtml(last));
    win.document.close();
    // 그림을 다 읽은 뒤 인쇄 창을 엶
    const go = () => { win.focus(); win.print(); };
    if (win.document.readyState === "complete") setTimeout(go, 200); else win.addEventListener("load", go);
  });

  await showSaved();
}

"""시안(console) 모양을 통합 저장소 모듈 화면(web/modules/<id>/)에 입힌다.

연결 코드(panel.js)는 건드리지 않는다. 바꾸는 것:
  - panel.css: 맨 앞에 '시안 껍데기' 블록(색 값 + ui- 부품 모양 + 제목줄 · 주의 상자)을 넣고,
    담당자가 쓴 모듈 규칙은 그 뒤에 그대로 둔다. 파일 전체는 [data-module="<id>"] { } 하나.
  - panel.html: 제목줄(제목 · 모듈 설명 · 실행 버튼) + 설명 + 결과 자리 + 아래 주의 상자.
    panel.js가 찾는 data-action · data-slot 이름은 그대로 둔다.

    python web/design/tools/build_panels.py   # 저장소 맨 위 폴더에서 실행
다시 돌려도 된다: 껍데기 블록만 새로 바뀐다.
"""
import re
import sys
from pathlib import Path

BEGIN = "/* ── 시안 껍데기 시작 (web/design/tools/build_panels.py가 씀 · 여기는 고치지 말고 그 파일에서 고침) ── */"
END = "/* ── 시안 껍데기 끝 · 아래는 모듈 담당 규칙 ── */"

# 시안 색 · 모양. 공용 tokens.css 값을 이 모듈 상자 안에서만 덮어쓴다 (다른 화면, 사이드바는 그대로).
SKIN = """
  --primary: #0e1d44; --primary-hover: #1f3266; --primary-text: #fff;
  --accent-predict: #2f5bd6; --accent-recommend: #2f5bd6; --accent-report: #0e1d44;
  --ok: #2f8f57; --ok-bg: #e5f4ec; --warn: #a86d14; --warn-bg: #fbf1df;
  --danger: #c94545; --danger-bg: #fbeaea; --info: #2f5bd6; --info-bg: #e8eefc;
  --neutral: #465065; --neutral-bg: #eef0f4;
  --text: #1a2233; --text-muted: #465065; --text-faint: #7d8699;
  --border: #e3e7ee; --border-strong: #0e1d44; --surface-muted: #f5f7fb;
  --radius-sm: 4px; --radius: 6px; --shadow: none;
  --cx-blue: #2f5bd6; --cx-blue-soft: #e8eefc;
  display: flex; flex-direction: column; gap: 14px;
  color: var(--text); font-size: 14px; line-height: 1.5;

  /* 제목줄: 큰 제목 · 모듈 설명 · 실행 버튼 */
  & .cx-title { display: flex; align-items: flex-end; gap: 8px 16px; flex-wrap: wrap; }
  & .cx-title h1 { margin: 0; font-size: 23px; font-weight: 800; letter-spacing: -.02em; word-break: keep-all; }
  & .cx-title .cx-mod { font-size: 13px; color: var(--text-muted); padding-bottom: 4px; }
  & .cx-title .cx-sp { flex: 1; }
  & .cx-lead { margin: -6px 0 0; font-size: 13px; color: var(--text-muted); word-break: keep-all; }

  /* 카드 */
  & .ui-stack { gap: 14px; }
  & .ui-grid { gap: 14px; }
  & .ui-card { gap: 8px; padding: 12px 16px; border: 1px solid var(--border); border-radius: 6px; box-shadow: none; }
  & .ui-card-title { font-size: 15px; font-weight: 800; }
  & .ui-section-title { display: flex; align-items: center; gap: 10px; margin: 0; font-size: 15px; font-weight: 800; }
  & .ui-section-title::before { content: ""; flex: none; width: 26px; height: 26px; border-radius: 4px;
    background: var(--cx-blue-soft) linear-gradient(var(--cx-blue), var(--cx-blue)) center / 10px 10px no-repeat; }
  & .ui-muted { color: var(--text-faint); font-size: 13px; }

  /* 버튼 · 배지 · 알림 · 표 */
  & .ui-btn { border: 1px solid var(--primary); color: var(--primary); background: #fff; border-radius: 4px; padding: 6px 12px; font-size: 13px; white-space: nowrap; }
  & .ui-btn:hover:not(:disabled) { background: #e9ecf3; }
  & .ui-btn-primary { background: var(--primary); color: #fff; }
  & .ui-btn-primary:hover:not(:disabled) { background: var(--primary-hover); }
  & .ui-badge { border-radius: 3px; padding: 1px 8px; font-size: 13px; }
  & .ui-alert { border-left: 3px solid currentColor; border-radius: 0 4px 4px 0; padding: 8px 12px; color: var(--text-muted); }
  & .ui-alert-warn { border-left-color: var(--warn); }
  & .ui-alert-danger { border-left-color: var(--danger); }
  & .ui-table th { background: var(--surface-muted); color: var(--text-muted); border-top: 1px solid var(--border); }
  & .ui-table td { color: var(--text); }

  /* 아래 주의 상자 (모든 화면 공통 문구) */
  & .cx-foot { display: flex; gap: 8px 16px; align-items: center; flex-wrap: wrap; padding: 8px 14px; font-size: 13px;
    color: var(--text-muted); background: var(--warn-bg); border: 1px solid #efd9ae; border-left: 4px solid var(--warn); border-radius: 4px; }
  & .cx-foot b { display: inline-flex; align-items: center; gap: 6px; color: var(--warn); }
  & .cx-foot b::before { content: "!"; width: 16px; height: 16px; display: grid; place-items: center; background: var(--warn); color: #fff; border-radius: 2px; font-size: 12px; }
  & .cx-foot span { color: var(--text); font-weight: 600; }

  @media (max-width: 600px) { & .cx-title h1 { font-size: 20px; } & .cx-title .ui-btn { flex: 1; justify-content: center; } }
  @media print { & .cx-title .ui-btn { display: none; } & .ui-card { break-inside: avoid; } }
"""

FOOT = ('<footer class="cx-foot"><b>연구용 참고 정보</b>'
        '<span>진단이나 처방을 대체하지 않습니다. 최종 판단은 의료진이 합니다.</span></footer>')

# 모듈별 panel.html. 담당 · 연결 이름(data-action, data-slot)은 원래 파일과 같다.
PANELS = {
    "lymph_node": ("A", "림프절 전이 예측", "모듈 1 · 생검 H&amp;E → 수술 후 림프절 전이",
                   '<button class="ui-btn ui-btn-primary" type="button" data-action="run">예측 결과 불러오기</button>',
                   "생검 H&amp;E 사진으로 수술 후 겨드랑이 림프절 전이 확률과 판정(저위험 / 전이 의심)을 보여 주고, "
                   "사진의 어느 곳이 확률을 올리고 내렸는지 표시합니다. 전이 개수는 예측하지 않습니다.",
                   '  <div class="ui-stack" data-slot="result" hidden></div>'),
    "recurrence": ("C", "원격 재발 위험 예측", "모듈 2 · 수술 H&amp;E → 10년 원격 재발",
                   '<button class="ui-btn ui-btn-primary" type="button" data-action="run">다시 불러오기</button>',
                   "수술 H&amp;E 사진에서 재발 관련 유전자 272개의 발현을 예측해 <b>수술 후 10년 안에 먼 장기로 전이될 확률</b>을 보여 주고, "
                   "Oncotype DX 검사가 필요한 고위험 후보를 고르는 근거를 줍니다. Oncotype 결과가 아니며 항암 이득은 판단하지 않습니다.",
                   '  <div class="ui-stack" data-slot="result" hidden></div>'),
    "similar_cases": ("D", "병리적 유사 환자 조회", "모듈 3 · 절제 H&amp;E + 임상 · TCGA-BRCA 673명",
                      '<button class="ui-btn ui-btn-primary" type="button" data-action="run">유사 환자 찾기</button>',
                      "절제 H&amp;E와 임상 정보가 비슷한 과거 환자 10명을 찾아 그들이 받은 치료와 경과를 보여 줍니다. "
                      "과거 사례이며 치료 권고가 아닙니다.",
                      '  <div class="sc-grid" data-slot="result" hidden></div>'),
    "prescription": ("공동", "처방 추천", "모듈 4 · 1단계 조건 확인 → 2단계 처방 선택",
                     "",
                     "mini 화면 1(처방 조건 확인)과 화면 2(처방 추천 · 선택)를 그대로 엽니다. "
                     "추천마다 근거 지침과 급여 기준 원문이 붙습니다.",
                     '  <section class="ui-card mini-frame-card">\n'
                     '    <div data-slot="error" hidden></div>\n'
                     '    <iframe class="mini-frame" data-slot="frame" title="mini 처방 화면"></iframe>\n'
                     '  </section>'),
    "report": ("D", "통합 리포트", "R · 앞 모듈 결과 모음",
               '<button class="ui-btn" type="button" data-action="pdf" disabled title="리포트를 먼저 만드세요">PDF로 저장</button>'
               '<button class="ui-btn ui-btn-primary" type="button" data-action="run">리포트 만들기</button>',
               "앞 모듈(림프절 · 재발 · 유사 환자 · 처방) 결과를 모듈마다 한 칸으로 정리합니다. 숫자는 각 모듈 결과를 그대로 옮깁니다.",
               '  <section class="ui-card">\n'
               '    <h3 class="ui-section-title">지금까지 실행한 모듈</h3>\n'
               '    <div data-slot="upstream"><p class="ui-muted">불러오는 중…</p></div>\n'
               '  </section>\n'
               '  <div class="result" data-slot="result" hidden></div>'),
}


def css_body(css, prefix):
    """[data-module] { ... } 안쪽(담당 규칙)만 꺼낸다. 예전 껍데기 블록은 뺀다."""
    start = re.search(r"^" + re.escape(prefix), css, re.M).start()   # 주석 안의 같은 글자는 건너뜀
    head = css[:start]
    inner = css[css.index("{", start) + 1: css.rstrip().rindex("}")]
    if "── 시안 껍데기 끝" in inner:   # 예전 블록은 표시 글자로 찾음 (주석 문구가 바뀌어도 됨)
        cut = inner.index("── 시안 껍데기 끝")
        inner = inner[inner.index("*/", cut) + 2:]
    return head, inner.strip("\n")


def build(repo):
    web = Path(repo) / "web" / "modules"
    for mid, (owner, title, mod, button, lead, slots) in PANELS.items():
        prefix = f'[data-module="{mid}"]'
        css_path = web / mid / "panel.css"
        head, inner = css_body(css_path.read_text(encoding="utf-8"), prefix)
        css = f"{head}{prefix} {{\n{BEGIN}{SKIN}{END}\n{inner}\n}}\n"
        css_path.write_text(css, encoding="utf-8", newline="\n")

        html_path = web / mid / "panel.html"
        first = html_path.read_text(encoding="utf-8").split("\n", 1)[0]
        comment = first if first.startswith("<!--") and first.endswith("-->") else \
            f"<!-- {title} 화면 (담당 {owner}). 이 폴더(web/modules/{mid}/)는 담당자가 자유롭게 고칩니다. 규칙: web/README.md -->"
        if mid == "prescription":
            comment = ("<!-- 처방 추천 (mini) 화면 (담당 공동). 이 폴더(web/modules/prescription/)는 담당자가 자유롭게 고칩니다. 규칙: web/README.md\n"
                       "     mini 화면 1(처방 조건 확정) → 화면 2(처방 추천 · 선택)를 그대로 엽니다 (modules/prescription/module.py). -->")
        sp = '<span class="cx-sp"></span>' + button if button else ""
        html = (f"{comment}\n<!-- 모양: 시안(web/design) 제목줄 · 카드 · 주의 상자. panel.js가 찾는 data-action · data-slot 이름은 그대로 -->\n"
                f'<div class="cx-title"><h1>{title}</h1><span class="cx-mod">{mod}</span>{sp}</div>\n'
                f'<p class="cx-lead">{lead}</p>\n<div class="ui-stack">\n{slots}\n</div>\n{FOOT}\n')
        html_path.write_text(html, encoding="utf-8", newline="\n")
        print(f"{mid}: panel.css · panel.html")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])

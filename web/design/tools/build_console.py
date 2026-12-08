"""업무 화면형(console) 화면 7개를 만든다: web/design/*.html

업무 화면형(console) 시안 7개를 만든다. 설명서: web/design/README.md
공통 모양은 console/console.css, 공통 동작은 console/console.js에 있다.
화면 안의 숫자 · 약 이름 · 그림은 모두 예시다 (screens/ 예시 값과 같음).

    python web/design/tools/build_console.py   # 저장소 맨 위 폴더에서 실행
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent   # web/design/

ICON = {
    "home": '<path d="M3 11l9-7 9 7v9h-6v-6H9v6H3z"/>',
    "read": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5"/>',
    "rx": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "doc": '<path d="M6 3h9l3 3v15H6z"/><path d="M9 12h6M9 16h6"/>',
    "cal": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    "check": '<path d="M5 12l4 4 10-10"/>',
    "list": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "target": '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8"/>',
    "chart": '<path d="M4 20V4M4 20h16"/><path d="M8 16l4-5 3 3 5-7"/>',
    "dna": '<path d="M7 3c0 6 10 6 10 12s-10 6-10 6M17 3c0 6-10 6-10 12"/><path d="M8 7h8M8 17h8"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 15-5 16 0"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    "img": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 8"/>',
    "filter": '<path d="M4 5h16l-6 8v6l-4-2v-4z"/>',
    "pill": '<rect x="3" y="9" width="18" height="7" rx="3.5" transform="rotate(-30 12 12.5)"/><path d="M9 7l4 7"/>',
    "won": '<path d="M4 7l3 10 3-8 2 0 3 8 3-10"/><path d="M3 11h18M3 14h18"/>',
    "text": '<path d="M5 5h14M12 5v14"/>',
    "warn": '<path d="M12 3l10 18H2z"/><path d="M12 10v4M12 17v.5"/>',
}


def ico(name):
    return f'<svg viewBox="0 0 24 24">{ICON[name]}</svg>'


def card_head(icon, title, sub="", end=""):
    """카드 제목 줄: 아이콘 · 제목 · 설명 · 오른쪽 버튼."""
    s = f'<span class="s">{sub}</span>' if sub else ""
    e = f'<span class="sp"></span>{end}' if end else ""
    return f'<div class="ch"><span class="ico">{ico(icon)}</span><h2>{title}</h2>{s}{e}</div>'


def src(*items):
    """출처 줄. 모든 결과 카드 아래에 둔다."""
    return '<div class="src">' + "".join(f"<span>{x}</span>" for x in items) + "</div>"


# ---------------------------------------------------------------- 공통 틀
PAGES = {  # 파일: (위쪽 메뉴 묶음, 탭 제목)
    "index.html": ("home", "환자 요약"),
    "lymph-node.html": ("read", "림프절 전이 판독"),
    "recurrence.html": ("read", "원격 재발 위험"),
    "similar-patients.html": ("read", "유사 환자 조회"),
    "rx-confirm.html": ("rx", "처방 추천 · 조건 확인"),
    "rx-select.html": ("rx", "처방 추천 · 처방 선택"),
    "report.html": ("report", "통합 리포트"),
}


# 환자 고르기 칸의 예시 명단 (통합 저장소 /api/patients 와 같은 ID). 예시 결과는 BC-0427만 있음.
PATIENTS = [("BC-0427", "54세 · HR+/HER2−"), ("BC-0512", "61세 · HER2+"),
            ("BC-0603", "47세 · 삼중음성"), ("VC-0101", "가상 차트")]


def picker():
    opts = "".join(f'<option value="{i}">{i} · {d}</option>' for i, d in PATIENTS)
    return (f'<label class="pick"><span>환자</span><select id="pt" aria-label="환자 고르기">{opts}</select></label>')


def nav(cur):
    grp = PAGES[cur][0]
    top = [("index.html", "home", "환자 요약"), ("lymph-node.html", "read", "판독"),
           ("rx-confirm.html", "rx", "처방"), ("report.html", "report", "리포트")]
    links = "".join(f'<a href="{h}"{" aria-current=\"page\"" if g == grp else ""}>{t}</a>' for h, g, t in top)

    def sub(h, t, badge, cls, also=()):
        cur_attr = ' aria-current="page"' if h == cur or cur in also else ""
        return f'<a href="{h}"{cur_attr}>{t}<b class="{cls}">{badge}</b></a>'

    def group(g, icon, title, subs):
        on = " on" if g == grp else ""
        return (f'<span class="grp{on}">{ico(icon)}{title}</span>\n    <div class="subs">' + "".join(subs) + "</div>")

    def single(h, icon, title, badge="", cls=""):
        cur_attr = ' aria-current="page"' if h == cur else ""
        b = f'<b class="{cls}">{badge}</b>' if badge else ""
        return f'<a href="{h}"{cur_attr}>{ico(icon)}{title}{b}</a>'

    return f"""  <header class="nav">
    <a class="brand" href="index.html"><svg viewBox="0 0 40 40" aria-hidden="true"><rect x="3" y="11" width="34" height="18" rx="2" fill="#fff"/><rect x="3" y="11" width="11" height="18" rx="2" fill="#2f5bd6"/><circle cx="25" cy="20" r="5" fill="#f2a6c3"/><circle cx="24" cy="19" r="1.6" fill="#0e1d44"/></svg>BC-CDSS</a>
    {links}
    <span class="sp"></span>
    <span class="ic" role="img" aria-label="알림 2건"><svg viewBox="0 0 24 24"><path d="M6 16V11a6 6 0 0112 0v5l2 2H4z"/><path d="M10 20a2 2 0 004 0"/></svg><i></i></span>
    <span class="ic" role="img" aria-label="설정"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg></span>
    <span class="me">DR-01 · 이 컴퓨터</span>
  </header>

  <nav class="side" aria-label="치료 순서 메뉴">
    {picker()}
    {single("index.html", "home", "환자 요약")}
    {group("read", "read", "판독", [sub("lymph-node.html", "1 림프절 전이", "42%", "b-hi"), sub("recurrence.html", "2 재발 위험", "확인", "b-w"), sub("similar-patients.html", "3 유사 환자", "5명", "b-ok")])}
    {group("rx", "rx", "처방", [sub("rx-confirm.html", "4 처방 추천", "빈 값 1", "b-w", also=("rx-select.html",))])}
    {single("report.html", "doc", "R 통합 리포트", "대기", "b-off")}
    <span class="gap"></span>
    <small>연구용 · 진단 대체 아님<br>차트 원문은 이 컴퓨터 밖으로 보내지 않음</small>
  </nav>
"""


FOOT = """    <footer><b>연구용 참고 정보</b><span>진단이나 처방을 대체하지 않습니다. 최종 판단은 의료진이 합니다.</span><span class="sp"></span><span>숫자 · 약 이름 · 그림은 예시 · 조직 그림은 실제 슬라이드 아님</span></footer>"""

DIALOG = """<dialog id="chunk" aria-label="근거 원문">
  <div class="dh"><span data-f="kind">진료 지침</span><b data-f="id"></b><span class="sp"></span><button type="button" data-close>닫기 Esc</button></div>
  <div class="db">
    <dl class="info"><dt>문서</dt><dd data-f="doc"></dd><dt>소단원</dt><dd data-f="section"></dd><dt>쪽</dt><dd data-f="page"></dd></dl>
    <pre class="raw" data-f="text"></pre>
    <p class="cut" data-f="cut"></p>
  </div>
</dialog>"""


def crumb_html(crumb):
    """경로는 흐리게, 환자 정보는 진하게 나눠 보여 준다."""
    path, _, who = crumb.partition("BC-0427")
    path = path.strip().removesuffix("&gt;").strip()
    return f'<span class="path">{path}</span><span class="who">BC-0427{who}</span>'


def page(name, crumb, buttons, h1, mod, tabs, body, style="", script="", after_main=""):
    title = PAGES[name][1]
    html = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · BC-CDSS</title>
<link rel="stylesheet" href="console.css">
<style>
{style.strip()}
</style>
</head>
<body>
<div class="app">
{nav(name)}
  <main class="main">
    <div class="crumbrow"><div class="crumb">{crumb_html(crumb)}</div><span class="sp"></span>{buttons}</div>
    <div class="title">
      <h1>{h1}</h1><span class="mod">{mod}</span>
      <span class="sp"></span>
      {tabs}
    </div>
{body}
{FOOT}
  </main>
</div>
{after_main}
<script src="console.js"></script>
<script>
{script.strip()}
</script>
</body>
</html>
"""
    (OUT / name).write_text(html, encoding="utf-8", newline="\n")


def tabs(*labels, gid="", targets=None):
    targets = targets or [None] * len(labels)
    g = f' id="{gid}"' if gid else ""
    bs = "".join(
        f'<button type="button" aria-pressed="{"true" if i == 0 else "false"}"'
        + (f' data-target="{t}"' if t else "") + f">{l}</button>"
        for i, (l, t) in enumerate(zip(labels, targets)))
    return f'<div class="tabs"{g}>{bs}</div>'


def patient(rows):
    base = [("가명 ID", "BC-0427"), ("성별 · 나이", "여 · 54세"), ("조직형", "침윤성 유관암")]
    return '<dl class="info">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in base + rows) + "</dl>"


# ================================================================ 환자 요약
def build_index():
    mods = [
        ("1", "림프절 전이", "lymph-node.html", "42<small>%</small>", "N+ 확률 · 기준선 25% 초과", "s-hi", "결과 있음", "S2–S4 · 2026-12-08"),
        ("2", "재발 위험", "recurrence.html", "18<small>%</small>", "10년 원격 재발 · 임상과 어긋남", "s-wa", "확인 필요", "S5–S7 · 2026-12-08"),
        ("3", "유사 환자", "similar-patients.html", "1<small>/5명</small>", "원격 재발 · 과거 사례, 권고 아님", "s-ok", "결과 있음", "S6 · TCGA-BRCA"),
        ("4", "처방 추천", "rx-confirm.html", "1<small>건</small>", "빈 값 · 폐경 상태", "s-wa", "확인 필요", "S3 · S6–S7"),
        ("R", "통합 리포트", "report.html", "—", "처방 시점별 리포트", "s-w", "대기", "모듈 결과 3건"),
    ]
    cards = "\n".join(f"""      <a class="card mod" href="{h}" data-st="{st}">
        <div class="ch"><span class="ico n">{n}</span><h2>{t}</h2><span class="sp"></span><span class="st {c}">{st}</span></div>
        <div class="big num">{v}</div><p>{d}</p>
        <div class="src"><span>{s}</span></div>
      </a>""" for n, t, h, v, d, c, st, s in mods)
    body = f"""    <div class="grid mods">
{cards}
    </div>
    <div class="grid lower">
      <section class="card">
        {card_head("user", "환자 정보", "예시 데이터")}
        {patient([("병기", "pT1c N0 · 등급 2"), ("아형", "HR+/HER2−"), ("현재 단계", "S6 보조 항암 결정")])}
        <div class="src"><span>화면 1 확정값 v1</span><span>병리 보고서 D4</span></div>
      </section>
      <section class="card">
        {card_head("warn", "확인할 일", "의료진 확인이 필요한 항목")}
        <ul class="checks">
          <li class="w"><span><b>재발 위험</b> · 임상 저위험, 모델 고위험으로 어긋남</span><a class="r" href="recurrence.html">열기</a></li>
          <li class="w"><span><b>처방 조건</b> · 폐경 상태가 차트에 없음</span><a class="r" href="rx-confirm.html">고르기</a></li>
          <li class="w"><span><b>림프절</b> · 영상 cN0과 모델 N+ 쪽이 어긋남</span><a class="r" href="lymph-node.html">열기</a></li>
          <li class="x"><span><b>수술 후 pN</b> · 병리 보고서 대기</span><span class="r">자동 비교</span></li>
        </ul>
      </section>
      <section class="card">
        {card_head("clock", "기록", "최근 순")}
        <ol class="tl">
          <li><time>2026-12-08</time><span>재발 위험 실행 · 18% 고위험</span></li>
          <li><time>2026-12-08</time><span>림프절 전이 예측 실행 · 42%</span></li>
          <li><time>2026-12-05</time><span>생검 H&amp;E 슬라이드 등록</span></li>
          <li><time>2026-12-01</time><span>영상 cN0 기록</span></li>
          <li><time>2026-11-09</time><span>S6 보조요법 리포트 생성</span></li>
          <li><time>2026-10-12</time><span>S3 치료 계획 리포트 생성</span></li>
        </ol>
      </section>
    </div>"""
    style = """
.mods{grid-template-columns:repeat(5,minmax(0,1fr))}
.mod{text-decoration:none;color:inherit;transition:border-color .15s}
.mod:hover{border-color:var(--blue)}
.mod .big{font-size:34px;font-weight:800;letter-spacing:-.02em;color:var(--ink);margin-top:4px}
.mod .big small{font-size:15px;color:var(--muted);margin-left:2px;font-weight:600}
.mod p{margin:2px 0 0;font-size:13px;color:var(--ink2)}
.lower{grid-template-columns:minmax(0,1fr) minmax(0,1.3fr) minmax(0,1fr);flex:1}
.mod{transition:opacity .2s,border-color .15s}
.checks b{font-weight:700}
.tl{list-style:none;margin:0;padding:0 0 0 14px;border-left:2px solid var(--blue-pale);font-size:13px}
.tl li{position:relative;padding:0 0 10px 10px;display:flex;gap:12px}
.tl li::before{content:"";position:absolute;left:-19px;top:6px;width:8px;height:8px;background:var(--blue)}
.tl time{color:var(--muted);white-space:nowrap;font-variant-numeric:tabular-nums}
@media(max-width:1200px){.mods{grid-template-columns:repeat(3,minmax(0,1fr))}}"""
    page("index.html", "환자 요약 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · HR+ / HER2−",
         '<a class="btn" href="report.html">리포트 보기</a><a class="btn p" href="rx-confirm.html">처방 조건 확인으로</a>',
         "확인할 일이 3건 있습니다", "BC-0427 · 치료 순서별 모듈 결과",
         tabs("전체", "확인 필요", "결과 있음", gid="flt"), body, style, INDEX_JS)


INDEX_JS = r"""
document.getElementById('flt').addEventListener('pick',e=>{const k=e.detail.textContent;
  document.querySelectorAll('.mod').forEach(c=>c.style.opacity=(k==='전체'||c.dataset.st===k)?'':'.35')});"""


# ================================================================ 2 림프절 전이 (signature/console.html과 같은 내용)
def build_lymph():
    body = f"""    <div class="grid fill lg">
      <div class="stack">
        <section class="card">
          <div class="ch"><span class="ico">{ico("cal")}</span><h2>12.08 판정</h2><span class="sp"></span><span class="pick num">2026-12-08 09:12</span></div>
          <dl class="kv num">
            <dt>N+ 확률 (보정)</dt><dd><b>42</b><small>%</small></dd>
            <dt>기준선 <small style="color:var(--muted)">민감도 90%</small></dt><dd><b class="k">25</b><small>%</small></dd>
            <dt>차이</dt><dd class="up">기준선보다 17%p 높음</dd>
          </dl>
          <div class="ruler num" id="ruler" aria-label="0에서 100 사이 42, 기준 25"></div>
        </section>
        <section class="card">
          {card_head("check", "자료 품질", "판정에 쓴 자료가 충분한지")}
          <dl class="kv num">
            <dt>종양 추정 면적</dt><dd><b class="k">18</b><small>%</small></dd>
            <dt>슬라이드 품질</dt><dd class="ok">양호 · 흐림 없음</dd>
          </dl>
        </section>
      </div>

      <section class="card" aria-label="근거 비교">
        {card_head("list", "근거 비교 리스트", "N0 ↔ N+ 근거끼리 맞는지", '<button class="btn">원문 전체 보기</button>')}
        <div class="tw"><table class="num">
          <thead><tr><th>근거</th><th>결과</th><th>날짜</th><th>출처</th><th>상태</th></tr></thead>
          <tbody>
            <tr><td>영상 cN</td><td>N0 · 음성</td><td>2026-12-01</td><td>초음파 보고서 D2 (예시)</td><td><span class="st s-ok">N0</span></td></tr>
            <tr><td>모델 판정</td><td>N+ 쪽 · 42%</td><td>2026-12-08</td><td>모듈 1 · 버전 (예시) · 학습 BCNB</td><td><span class="st s-hi">N+ 쪽</span></td></tr>
            <tr><td>수술 후 pN</td><td>—</td><td>—</td><td>병리 보고서 (아직 없음)</td><td><span class="st s-w">대기</span></td></tr>
            <tr><td>입력 · 생검 H&amp;E</td><td>1장 · 20배</td><td>2026-10-12</td><td>BX-01</td><td><span class="st s-in">사용</span></td></tr>
            <tr><td>입력 · 병리 보고서</td><td>침윤성 유관암</td><td>2026-10-12</td><td>문서 D4</td><td><span class="st s-in">사용</span></td></tr>
          </tbody>
        </table></div>
        <p class="tnote"><b>근거 불일치</b> · 영상은 음성, 모델은 양성 쪽입니다. 수술 후 pN이 들어오면 자동으로 다시 비교합니다.</p>
      </section>

      <section class="card big" aria-label="모델이 주목한 부위">
        {card_head("target", "모델이 주목한 부위", "생검 H&amp;E · 20배 · 예시 그림", tabs("등고선", "끄기", gid="iso") + '<div class="tabs"><button type="button" aria-pressed="false">2.5×</button><button type="button" aria-pressed="false">10×</button><button type="button" aria-pressed="true">20×</button></div>')}
        <div class="panes">
          <div class="pane"><div class="fig" id="fig"><svg id="slide" role="img" aria-label="자리 표시 조직 그림과 모델 주목도 등고선"></svg></div></div>
          <div class="pane chart">
            <div class="plot num" id="plot"></div>
            <div class="xl"><span>ROI-1</span><span>ROI-2</span><span>ROI-3</span><span>ROI-4</span><span>ROI-5</span></div>
            <div class="leg"><i></i>주목 부위 점수 (0–1)</div>
          </div>
        </div>
      </section>
    </div>"""
    style = """
.main{overflow:hidden}
.lg{grid-template-columns:minmax(300px,.78fr) minmax(0,2fr);grid-template-rows:auto minmax(0,1fr);padding-bottom:10px}
.big{grid-column:1/3;display:flex;flex-direction:column;min-height:0}
.panes{flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:14px}
.pane{border:1px solid var(--line);border-radius:6px;position:relative;min-height:0;display:flex;flex-direction:column}
.chart{padding:14px 16px 10px;flex:1;display:flex;flex-direction:column;min-height:0}
.plot{flex:1;min-height:110px;margin-top:22px;position:relative;margin-left:32px;border-left:1px solid var(--line);border-bottom:1px solid var(--line)}
.plot .gl{position:absolute;left:0;right:0;border-top:1px dashed var(--line)}
.plot .yl{position:absolute;left:-32px;font-size:13px;color:var(--muted);transform:translateY(-50%)}
.cols{position:absolute;inset:0 6px 0 6px;display:grid;grid-template-columns:repeat(5,1fr);align-items:end;gap:14px}
.cols div{position:relative;height:100%;display:flex;align-items:flex-end;justify-content:center}
.cols i{width:34px;background:var(--blue-pale);border-radius:2px 2px 0 0}
.cols div.on i{background:var(--blue)}
.cols .tip{position:absolute;left:50%;transform:translate(-50%,-130%);background:var(--blue);color:#fff;font-size:13px;font-weight:700;padding:1px 9px;border-radius:999px;white-space:nowrap}
.xl{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin:4px 6px 0 38px;text-align:center;font-size:13px;color:var(--muted)}
.leg{display:flex;justify-content:center;gap:8px;align-items:center;font-size:13px;color:var(--ink2);margin-top:8px}
.leg i{width:10px;height:10px;background:var(--blue)}
@media(max-width:900px){.main{overflow:visible}.panes{grid-template-columns:minmax(0,1fr)}.plot{min-height:180px}}
@media(max-width:600px){.cols i{width:22px}.cols,.xl{gap:8px}}"""
    script = r"""
{
const V=42,CUT=25,r=document.getElementById('ruler');
let h='<div class="track"></div><div class="fill" style="width:'+V+'%"></div>';
for(let t=0;t<=100;t+=25)h+='<i class="tk" style="left:'+t+'%"></i><span class="lb" style="left:'+t+'%'+(t===CUT?';color:var(--ink);font-weight:700':'')+'">'+(t===CUT?'기준 25':t)+'</span>';
r.innerHTML=h+'<i class="cut" style="left:'+CUT+'%"></i>';

/* 막대: 주목 부위 점수, 고른 부위 강조 */
const P=[.94,.88,.81,.77,.70],plot=document.getElementById('plot');
function bars(sel){let g='';[1,.75,.5,.25].forEach(y=>{g+='<i class="gl" style="top:'+((1-y)*100)+'%"></i><span class="yl" style="top:'+((1-y)*100)+'%">'+y.toFixed(2)+'</span>'});
  g+='<span class="yl" style="top:100%">0</span><div class="cols">'+P.map((v,i)=>'<div class="'+(i===sel?'on':'')+'">'+(i===sel?'<span class="tip" style="bottom:'+(v*100)+'%">'+v.toFixed(2)+'</span>':'')+'<i style="height:'+(v*100)+'%"></i></div>').join('')+'</div>';
  plot.innerHTML=g}
bars(0);

const svg=document.getElementById('slide'),fig=document.getElementById('fig');
const HOT=[{x:.40,y:.48,r:.15,v:.94,n:'ROI-1'},{x:.66,y:.40,r:.10,v:.88,n:'ROI-2'},{x:.28,y:.70,r:.07,v:.81,n:'ROI-3'}];
let SEL=-1;
function draw(){
  const cs=getComputedStyle(fig),INK=cs.getPropertyValue('--fig-ink').trim(),MUT=cs.getPropertyValue('--fig-mut').trim(),HOTC=cs.getPropertyValue('--fig-hot').trim();
  const W=fig.clientWidth,H=fig.clientHeight,S=Math.min(W,H*1.5);
  let o=CDSS.tissue(W,H,7,{hot:HOT});
  let iso='<g class="iso">';
  HOT.forEach((p,j)=>{const dim=SEL>=0&&SEL!==j;for(let k=4;k>=1;k--){iso+='<path d="'+CDSS.blob(p.x*W,p.y*H,p.r*S*k/4,50+j*9+k,.42)+'" fill="'+HOTC+'" fill-opacity="'+(dim?0:(k===1?.22:.05))+'" stroke="'+HOTC+'" stroke-opacity="'+(dim?.15:(.25+.18*(4-k)))+'" stroke-width="'+(k===1?2:1.3)+'"/>'}
    const bx=p.x*W+p.r*S*.72,by=p.y*H-p.r*S*.62;
    iso+='<line x1="'+(p.x*W)+'" y1="'+(p.y*H)+'" x2="'+bx+'" y2="'+by+'" stroke="'+INK+'" stroke-width="1" opacity="'+(dim?.3:1)+'"/><circle cx="'+(p.x*W)+'" cy="'+(p.y*H)+'" r="3" fill="'+INK+'"/>';
    iso+='<text x="'+(bx+4)+'" y="'+(by-2)+'" font-size="14" font-weight="700" fill="'+INK+'" opacity="'+(dim?.4:1)+'">'+p.n+' · '+p.v.toFixed(2)+'</text>'});
  o+=iso+'</g>';
  o+='<text x="14" y="24" font-size="13" fill="'+MUT+'">자리 표시 그림 · 실제 슬라이드 아님</text>';
  o+='<line x1="16" y1="'+(H-18)+'" x2="96" y2="'+(H-18)+'" stroke="'+INK+'" stroke-width="3"/><text x="16" y="'+(H-26)+'" font-size="13" fill="'+INK+'">500 µm (예시)</text>';
  o+='<g transform="translate('+(W-150)+','+(H-28)+')"><text x="0" y="-8" font-size="13" fill="'+MUT+'">주목도 낮음 → 높음</text>'+[.05,.12,.2,.3].map((a,i)=>'<rect x="'+(i*32)+'" y="0" width="30" height="10" fill="'+HOTC+'" fill-opacity="'+(a*2.6)+'"/>').join('')+'</g>';
  svg.setAttribute('viewBox','0 0 '+W+' '+H);svg.innerHTML=o}
new ResizeObserver(()=>draw()).observe(fig);

document.getElementById('iso').addEventListener('pick',e=>fig.classList.toggle('off',e.detail.textContent==='끄기'));
document.getElementById('roi').addEventListener('pick',e=>{const i=[...e.currentTarget.children].indexOf(e.detail)-1;SEL=i<3?i:-1;bars(i<0?0:i);draw()});
}"""
    page("lymph-node.html", "판독 &gt; 림프절 전이 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · cT1c N0 · HR+ / HER2−",
         '<button class="btn">리포트에 담기</button><a class="btn p" href="rx-confirm.html">처방 조건 확인으로</a>',
         "전이 가능성이 기준선을 넘었습니다", "모듈 1 · 림프절 전이 예측 · 수술 전",
         tabs("전체", "ROI-1", "ROI-2", "ROI-3", "ROI-4", "ROI-5", gid="roi"), body, style, script)


# ================================================================ 3 원격 재발
def X(v):
    return 50 + v * 17


def YS(y):
    return round(y * 1.3)


def build_recurrence():
    pts = [(40, 160), (70, 150), (90, 46), (117, 46), (150, 46), (180, 102), (230, 130), (290, 150), (380, 158), (480, 160)]
    q = [f"{50 + (x - 40) * 17 / 11:.0f} {YS(y)}" for x, y in pts]
    curve = f"M{q[0]} C{q[1]}, {q[2]}, {q[3]} C{q[4]}, {q[5]}, {q[6]} C{q[7]}, {q[8]}, {q[9]} Z"
    dist = f"""<svg class="c" viewBox="0 0 760 262" role="img" aria-label="학습 집단의 재발 확률 분포와 이 환자 18%">
            <rect x="{X(0)}" y="{YS(20)}" width="{X(10)-X(0)}" height="{YS(140)}" fill="#eef6f1"/>
            <rect x="{X(10)}" y="{YS(20)}" width="{X(15)-X(10)}" height="{YS(140)}" fill="#fbf4e6"/>
            <rect x="{X(15)}" y="{YS(20)}" width="{X(40)-X(15)}" height="{YS(140)}" fill="#fbecec"/>
            <text x="{(X(0)+X(10))/2}" y="{YS(20)+18}" text-anchor="middle">저</text>
            <text x="{(X(10)+X(15))/2}" y="{YS(20)+18}" text-anchor="middle">중</text>
            <text x="{(X(15)+X(40))/2}" y="{YS(20)+18}" text-anchor="middle">고</text>
            <path d="{curve}" fill="#dde6fb" stroke="#2f5bd6" stroke-width="1.5"/>
            <line x1="{X(0)}" y1="{YS(160)}" x2="{X(40)}" y2="{YS(160)}" stroke="#c5cbd6"/>
            {''.join(f'<text x="{X(v)}" y="{YS(160)+18}" text-anchor="middle">{v}%</text>' for v in (0, 10, 20, 30, 40))}
            <line x1="{X(18)}" y1="{YS(30)}" x2="{X(18)}" y2="{YS(160)}" stroke="#c94545" stroke-width="2"/>
            <rect x="{X(18)-5}" y="{YS(160)-30}" width="10" height="10" fill="#c94545"/>
            <text class="k" x="{X(18)+8}" y="{YS(30)+14}" style="fill:#c94545">이 환자 18%</text>
            <text x="{X(40)}" y="{YS(160)+38}" text-anchor="end">예시 그림 · 분포와 구간 경계는 자리 표시</text>
          </svg>"""
    genes = [("MKI67", .90), ("CCNB1", .72), ("AURKA", .64), ("BIRC5", .51), ("MYBL2", .44)]
    gbars = "\n".join(f'<div class="gb"><span>{g}</span><i><em style="width:{v*100:.0f}%"></em></i><b class="num">{v:.2f}</b></div>' for g, v in genes)
    body = f"""    <div class="grid rc">
      <section class="card" id="c-prob">
        {card_head("chart", "10년 원격 재발 확률", "", '<span class="st s-up">고위험 구간</span>')}
        <dl class="kv num">
          <dt>원격 재발 확률 (10년)</dt><dd><b>18</b><small>%</small></dd>
          <dt>위험군</dt><dd class="up">고위험</dd>
          <dt>실행</dt><dd class="num" style="font-size:13px;color:var(--ink2)">2026-12-08 10:40</dd>
        </dl>
        {src("모듈 2 · 모델 버전 (예시)", "학습 METABRIC", "검증 SCAN-B", "입력 절제 H&amp;E 1장")}
      </section>
      <section class="card" id="c-cmp">
        {card_head("list", "임상 위험 vs 모델 위험", "같은 환자를 두 방법으로")}
        <div class="vs">
          <div><span>임상 <small>pT1c N0 · 등급 2</small></span><b class="ok">저위험</b></div>
          <div><span>모델 <small>절제 H&amp;E</small></span><b class="up">고위험</b></div>
        </div>
        <p class="note"><b>Oncotype DX 검사 고려</b>임상 저위험이지만 H&amp;E 기반 재발 위험이 높습니다. 연구용 추정치이며 Oncotype 결과가 아닙니다.</p>
      </section>
      <section class="card">
        {card_head("check", "실행 조건", "", '<span class="st s-ok">모두 충족</span>')}
        <ul class="checks">
          <li>HR+/HER2−<span class="r">화면 1 확정값</span></li>
          <li>림프절 음성 · 종양 0.5 cm 초과<span class="r">병리 보고서</span></li>
          <li>선행항암 없음<span class="r">치료 기록</span></li>
        </ul>
        <p class="note i"><b>다음 단계</b>처방 모듈로 위험군 태그를 전달합니다. 검사 여부는 의료진이 정합니다.</p>
      </section>
      <section class="card wide">
        {card_head("chart", "학습 집단 분포 위 이 환자 위치", "막대 영역 = 학습 집단 · 빨간 선 = 이 환자")}
        {dist}
      </section>
      <section class="card" id="c-gene">
        {card_head("dna", "점수에 크게 기여한 유전자", "예시 · 상위 5개")}
        <div class="genes">{gbars}</div>
        {src("기여도 계산 방법 (자리)", "모델 버전 (예시)")}
      </section>
      <section class="card">
        {card_head("user", "환자 정보", "예시 데이터")}
        {patient([("병기", "pT1c N0 · 등급 2"), ("아형", "HR+/HER2−"), ("현재 단계", "S5 수술 후 병리")])}
      </section>
    </div>"""
    style = """
.rc{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr) minmax(0,1fr);grid-template-rows:auto auto}
.wide{grid-column:1/3;grid-row:2/4}
.vs{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px}
.vs div{border:1px solid var(--line);border-radius:var(--r);padding:10px 12px;display:flex;flex-direction:column;gap:4px}
.vs span{font-size:13px;color:var(--ink2)}.vs small{color:var(--muted);margin-left:4px}
.vs b{font-size:24px;font-weight:800}.vs .ok{color:var(--good)}.vs .up{color:var(--up)}
.genes{display:flex;flex-direction:column;gap:9px;margin-top:4px}
.gb{display:grid;grid-template-columns:62px minmax(0,1fr) 38px;align-items:center;gap:10px;font-size:13px}
.gb span{font-family:ui-monospace,Consolas,monospace;color:var(--ink2)}
.gb i{height:10px;background:var(--blue-pale);border-radius:2px;overflow:hidden}
.gb em{display:block;height:100%;background:var(--blue)}
.gb b{text-align:right}"""
    page("recurrence.html", "판독 &gt; 원격 재발 위험 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · pT1c N0 · HR+ / HER2−",
         '<button class="btn">리포트에 담기</button><a class="btn p" href="similar-patients.html">유사 환자 보기</a>',
         "임상은 저위험, 모델은 고위험입니다", "모듈 2 · 원격 재발 위험 예측 · 수술 후",
         tabs("개요", "임상 vs 모델", "기여 유전자", targets=["c-prob", "c-cmp", "c-gene"]), body, style)


# ================================================================ 4 유사 환자
CASES = [("1", .91, "54세 · pT2N0 · IDC", 1, "항암+내분비", "AC-T → 타목시펜", None, 4.0),
         ("2", .88, "52세 · pT2N0 · IDC", 2, "내분비 단독", "타목시펜 단독", 2.0, 2.0),
         ("3", .86, "58세 · pT2N0 · IDC", 2, "내분비 단독", "AI 단독", None, 5.0),
         ("4", .84, "55세 · pT2N0 · IDC", 1, "항암+내분비", "AC-T → AI", None, 3.0),
         ("5", .82, "60세 · pT2N0 · ILC", 2, "내분비 단독", "AI 단독", None, 3.0)]


def YX(y):
    return 64 + y * 46


def build_similar():
    rows = "\n".join(
        f'<tr><td class="num">{n}</td><td class="num"><span class="sim"><i style="width:{s*100:.0f}%"></i></span>{s:.2f}</td><td>{c}</td>'
        f'<td><span class="st {"s-hi" if g == 1 else "s-in"}">{gn}</span></td><td>{tx}</td>'
        + (f'<td><span class="st s-up">{int(ev)}년 원격 재발</span></td>' if ev else f'<td>{int(fu)}년 무재발</td>')
        + '<td class="mono">TCGA-…</td></tr>' for n, s, c, g, gn, tx, ev, fu in CASES)
    lanes = ""
    for i, (n, s, c, g, gn, tx, ev, fu) in enumerate(CASES):
        y = 16 + i * 30
        col = "#2f5bd6" if g == 1 else "#8fa6e6"
        lanes += f'<text class="k" x="0" y="{y+10}">#{n}</text><text x="24" y="{y+10}">{s:.2f}</text>'
        lanes += f'<rect x="{YX(0)}" y="{y}" width="{YX(6)-YX(0)}" height="12" fill="#eef1f6"/>'
        lanes += f'<rect x="{YX(0)}" y="{y}" width="{YX(fu)-YX(0)}" height="12" fill="{col}"/>'
        if ev:
            lanes += f'<rect x="{YX(ev)-6}" y="{y}" width="12" height="12" fill="#c94545" transform="rotate(45 {YX(ev)} {y+6})"/>'
        else:
            lanes += f'<line x1="{YX(fu)+4}" y1="{y-3}" x2="{YX(fu)+4}" y2="{y+15}" stroke="#1a2233" stroke-width="2"/>'
    ticks = "".join(f'<line x1="{YX(t)}" y1="8" x2="{YX(t)}" y2="160" stroke="#e3e7ee" stroke-dasharray="3 3"/><text x="{YX(t)}" y="176" text-anchor="middle">{t}년</text>' for t in range(0, 7))
    swim = f'<svg class="c" viewBox="0 0 352 182" role="img" aria-label="유사 환자 5명의 추적 경과">{ticks}{lanes}</svg>'
    feats = [("나이", .55, .58), ("종양 크기", .6, .64), ("Ki-67", .5, .42), ("ER %", .9, .86), ("PR %", .4, .52), ("등급", .5, .5)]
    fb = "\n".join(f'<div class="fb"><span>{k}</span><i><em style="width:{a*100:.0f}%"></em><u style="left:{b*100:.0f}%"></u></i><b class="num">{a:.2f}</b></div>' for k, a, b in feats)
    body = f"""    <div class="grid sp4">
      <section class="card filt">
        <div class="frow">
          <span class="ico">{ico("filter")}</span><h2>임상 필터</h2>
          <div class="chips"><span class="chip on"><em>아형</em>HR+/HER2−</span><span class="chip on"><em>pT</em>pT2</span><span class="chip on"><em>pN</em>pN0</span><span class="chip on"><em>폐경</em>폐경 후</span><span class="chip"><em>보여 줄 수</em>5명</span></div>
          <span class="sp"></span><button class="btn g">조건 바꾸기</button>
        </div>
        <p class="note"><b>과거 사례 · 권고 아님</b>비슷한 환자가 받은 치료와 경과입니다. 치료 효과로 해석하지 않습니다. 최종 판단은 의료진이 합니다.</p>
      </section>
      <section class="card" id="c-he">
        {card_head("img", "H&amp;E 비교", "질문 환자와 가장 비슷한 사례")}
        <div class="thumbs">
          <figure><svg viewBox="0 0 200 150" data-seed="20" role="img" aria-label="질문 환자 자리 표시 조직 그림"></svg><figcaption><b>질문 환자</b></figcaption></figure>
          <figure><svg viewBox="0 0 200 150" data-seed="21" role="img" aria-label="사례 1 자리 표시 조직 그림"></svg><figcaption>#1 · 0.91</figcaption></figure>
          <figure><svg viewBox="0 0 200 150" data-seed="22" role="img" aria-label="사례 2 자리 표시 조직 그림"></svg><figcaption>#2 · 0.88</figcaption></figure>
        </div>
        {src("절제 H&amp;E · 종양 타일", "자리 표시 그림 · 실제 슬라이드 아님")}
      </section>
      <section class="card">
        {card_head("chart", "임상 특징 비교", "0–1로 맞춘 값 · 예시")}
        <div class="feats">{fb}</div>
        <div class="lg2"><span><i class="a"></i>질문 환자</span><span><i class="b"></i>상위 5명 평균</span></div>
      </section>
      <section class="card">
        {card_head("list", "군별 경과", "같은 조건 5명")}
        <div class="tw"><table class="num"><thead><tr><th>군</th><th>환자</th><th>원격 재발</th></tr></thead>
          <tbody><tr><td>항암+내분비</td><td>2</td><td>0</td></tr><tr><td>내분비 단독</td><td>3</td><td>1</td></tr></tbody></table></div>
        <p class="note" style="margin-top:10px"><b>읽을 때 주의</b>숫자가 작아 비교 근거가 되지 않아요. 치료는 무작위로 정해지지 않았고, 추적 기간이 다르며, TCGA는 다른 나라 · 시기 자료입니다.</p>
      </section>
      <section class="card cases" id="c-list">
        {card_head("list", "사례 목록", "조건이 같은 환자 중 H&amp;E 임베딩 유사도 순")}
        <div class="tw"><table class="num">
          <thead><tr><th>#</th><th class="l">유사도</th><th>환자</th><th>군</th><th>받은 치료</th><th>경과</th><th>ID</th></tr></thead>
          <tbody>{rows}</tbody></table></div>
        {src("TCGA-BRCA (GDC) 임상 · 추적 자료", "임베딩 H-optimus-0 · 버전", "DB 기준 날짜")}
      </section>
      <section class="card cases" id="c-fu">
        {card_head("clock", "추적 경과", "5명 · 0–6년")}
        {swim}
        <div class="lg2"><span><i class="a"></i>항암+내분비</span><span><i class="c"></i>내분비 단독</span><span><i class="d"></i>원격 재발</span><span><i class="b"></i>추적 끝</span></div>
      </section>
    </div>"""
    style = """
.sp4{grid-template-columns:minmax(0,1.05fr) minmax(0,1fr) minmax(0,1fr)}
.filt{grid-column:1/4}
.frow{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.frow .ico{width:26px;height:26px;border-radius:var(--r);background:var(--blue-soft);display:grid;place-items:center}
.frow .ico svg{width:15px;height:15px;stroke:var(--blue);fill:none;stroke-width:2}
.frow h2{font-size:15px;margin:0 6px 0 0;font-weight:800}.frow .sp{flex:1}
.cases:first-of-type{grid-column:auto}
#c-list{grid-column:1/3}
.thumbs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.thumbs figure{margin:0;border:1px solid var(--line);border-radius:var(--r);overflow:hidden;background:var(--glass)}
.thumbs figure:first-child{border-color:var(--blue);box-shadow:inset 0 0 0 1px var(--blue)}
.thumbs svg{display:block;width:100%;height:auto}
.thumbs figcaption{font-size:13px;text-align:center;padding:4px;border-top:1px solid var(--line);color:var(--ink2)}
.feats{display:flex;flex-direction:column;gap:8px}
.fb{display:grid;grid-template-columns:70px minmax(0,1fr) 36px;gap:10px;align-items:center;font-size:13px}
.fb span{color:var(--ink2)}
.fb i{position:relative;height:10px;background:var(--blue-pale);border-radius:2px}
.fb em{position:absolute;left:0;top:0;bottom:0;background:var(--blue);border-radius:2px}
.fb u{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink);margin-left:-1px}
.fb b{text-align:right}
.lg2{display:flex;gap:16px;font-size:13px;color:var(--ink2);margin-top:10px}
.lg2 i{display:inline-block;width:10px;height:10px;margin-right:6px;vertical-align:-1px}
.lg2 .a{background:var(--blue)}.lg2 .b{width:2px;height:14px;background:var(--ink);vertical-align:-3px}.lg2 .c{background:#8fa6e6}.lg2 .d{background:#c94545;transform:rotate(45deg)}
.lg2{flex-wrap:wrap;gap:6px 14px}
.sim{display:inline-block;width:46px;height:6px;background:var(--blue-pale);margin-right:8px;vertical-align:2px}
.sim i{display:block;height:100%;background:var(--blue)}
.mono{font-family:ui-monospace,Consolas,monospace;color:var(--muted)}"""
    script = r"""
document.querySelectorAll('.thumbs svg').forEach(s=>{s.innerHTML=CDSS.tissue(200,150,+s.dataset.seed,{density:90,lobes:[[.45,.5,.42],[.72,.42,.22],[.28,.68,.2]]})});"""
    page("similar-patients.html", "판독 &gt; 유사 환자 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · pT2 N0 · HR+ / HER2−",
         '<button class="btn">회의 자료에 담기</button><button class="btn">리포트에 담기</button>',
         "같은 조건 5명 중 1명이 원격 재발했습니다", "모듈 3 · 병리적 유사 환자 조회 · DB TCGA-BRCA (GDC)",
         tabs("개요", "사례 목록", "추적 경과", targets=["c-he", "c-list", "c-fu"]), body, style, script)


# ================================================================ 4 처방 추천 · 1단계 조건 확인 (팀 화면 1)
def steps(cur):
    a = ' aria-current="page"'
    return (f'<div class="tabs"><a href="rx-confirm.html"{a if cur == 1 else ""}><b>1</b>조건 확인</a>'
            f'<a href="rx-select.html"{a if cur == 2 else ""}><b>2</b>처방 선택</a></div>')


def build_rx_confirm():
    body = f"""    <div class="grid rx">
      <section class="card doc">
        {card_head("text", "원문", "병리 보고서 D4 · 2026-10-12")}
        <pre id="raw">IMMUNOHISTOCHEMISTRY
<mark data-k="er">ER  : Positive, 90%, strong</mark>
<mark data-k="pr">PR  : Positive, 40%</mark>
<mark data-k="her2">HER2 (4B5): 2+ (equivocal)</mark>
<mark data-k="her2">SISH: HER2/CEP17 ratio 1.4, not amplified</mark>
<mark data-k="ki">Ki-67: 25%</mark></pre>
        <p class="tnote">처방 조건 표의 행을 누르면 원문 위치가 <b>노란색</b>으로 강조됩니다.</p>
        {src("병리 보고서 · 2026-10-12", "문서 ID · 줄 위치")}
      </section>
      <section class="card">
        {card_head("rx", "처방 조건", "규칙이 만든 값", '<span class="st s-ok">확인 3</span><span class="st s-hi">바꾼 값 1</span><span class="st s-wa">빈 값 1</span>')}
        <div class="tw"><table>
          <thead><tr><th>항목</th><th class="l">값</th><th class="l">출처</th><th>상태</th></tr></thead>
          <tbody>
            <tr data-mark="her2"><td>아형</td><td class="l"><b>HR+ · HER2 저발현</b></td><td class="l">바이오마커 규칙 (B)</td><td><span class="st s-ok">규칙 ✓</span></td></tr>
            <tr><td>세팅 · 차수</td><td class="l wrap"><b>전이성 · 2차</b> <s>1차</s><br><small class="why">사유: 이전 CDK4/6 치료 반영</small></td><td class="l">의사 변경</td><td><span class="st s-hi">바꾼 값</span></td></tr>
            <tr><td>이전 치료</td><td class="l"><b>CDK4/6 억제제 + AI</b></td><td class="l">투약 기록</td><td><span class="st s-ok">확인 ✓</span></td></tr>
            <tr class="need"><td>폐경 상태</td><td class="l"><div class="tabs" id="meno"><button type="button" aria-pressed="false">폐경 전</button><button type="button" aria-pressed="false">폐경 후</button></div></td><td class="l">차트에 기록 없음</td><td><span class="st s-wa" id="meno-st">빈 값</span></td></tr>
            <tr><td>이미지 모듈</td><td class="l">림프절 전이 예측 결과 없음</td><td class="l">—</td><td><span class="st s-w">조건 없음</span></td></tr>
          </tbody>
        </table></div>
        {src("규칙: 바이오마커 모듈 (B)", "이미지 모듈 결과는 조건 행으로만")}
      </section>
      <div class="stack">
        <section class="card">
          {card_head("user", "환자 정보", "예시 데이터")}
          {patient([("세팅", "전이성"), ("아형", "HR+ · HER2 저발현"), ("현재 단계", "S3 · 처방")])}
        </section>
        <section class="card">
          {card_head("check", "확인 진행")}
          <dl class="kv num">
            <dt>확인</dt><dd><b class="k">3</b></dd>
            <dt>바꾼 값</dt><dd><b>1</b></dd>
            <dt>빈 값</dt><dd><b class="k" id="empty-n" style="color:var(--warn)">1</b></dd>
          </dl>
          <p class="note i" style="margin-top:10px"><b>규칙 값</b>바이오마커 상태는 규칙이 정합니다. 모델이 바꾸지 않습니다.</p>
        </section>
      </div>
    </div>
    <div class="actionbar">
      <span class="todo" id="todo">남은 일 <b>폐경 상태 고르기</b></span>
      <span class="sp"></span>
      <span class="todo">확정자 DR-01</span>
      <a class="btn p" id="go" href="rx-select.html" aria-disabled="true">확정하고 처방 선택으로 →</a>
    </div>"""
    style = """
.rx{grid-template-columns:minmax(0,.85fr) minmax(0,1.6fr) minmax(0,.8fr)}
.doc pre{margin:0;padding:12px 14px;background:var(--head);border:1px solid var(--line);border-radius:var(--r);font:13px/1.9 ui-monospace,Consolas,monospace;white-space:pre-wrap;color:var(--ink2)}
.doc mark{background:none;color:inherit;padding:1px 2px;border-radius:2px}
.doc mark.on{background:#ffe9a8;color:var(--ink);box-shadow:0 0 0 1px #e8c45a}
td b{font-weight:700}
td s{color:var(--muted);margin-left:4px}
.why{color:var(--muted)}
tr.need td{background:var(--warn-soft)}
tr.need .tabs{background:#fff}"""
    script = r"""
const raw=document.getElementById('raw');
document.querySelectorAll('tr[data-mark]').forEach(tr=>tr.addEventListener('click',()=>{
  document.querySelectorAll('tr.on').forEach(x=>x.classList.remove('on'));tr.classList.add('on');
  raw.querySelectorAll('mark').forEach(m=>m.classList.toggle('on',m.dataset.k===tr.dataset.mark))}));
document.querySelector('tr[data-mark]').click();
const go=document.getElementById('go');
go.addEventListener('click',e=>{if(go.getAttribute('aria-disabled')==='true')e.preventDefault()});
document.getElementById('meno').addEventListener('pick',e=>{
  const st=document.getElementById('meno-st');st.className='st s-hi';st.textContent='의사 입력';
  e.currentTarget.closest('tr').classList.remove('need');
  document.getElementById('empty-n').textContent='0';
  document.getElementById('todo').innerHTML='남은 일 없음 · 폐경 상태 <b style="color:var(--blue)">'+e.detail.textContent+'</b>';
  go.setAttribute('aria-disabled','false')});"""
    page("rx-confirm.html", "처방 추천 &gt; 1 조건 확인 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · 전이성 · HR+ / HER2 저발현",
         '<button class="btn g">차트 다시 불러오기</button>',
         "처방 조건 1건을 더 확인해야 합니다", "모듈 4 · 처방 추천 · 1단계 조건 확인 · 차트 원문은 이 컴퓨터 안에서만",
         steps(1), body, style, script)


# ================================================================ 4 처방 추천 · 2단계 처방 선택 (팀 화면 2)
RX_JS = r"""
/* 추천 데이터: 팀 서버 /api/rec/status 응답과 같은 모양 (ranked · chunks).
   예시 화면에서는 아래 EXAMPLE을 쓰고, 근거 ID와 원문 칸은 비워 둔다. 지어낸 원문을 넣지 않는다. */
const EXAMPLE={example:true,shown:5,
  ranked:[
    {index:0,therapy:'풀베스트란트 + 카피바서팁',guideline_source:'ESMO',evidence:null,tags:['PIK3CA 변이','2차'],
     rationale:'추천 이유 한 문장. [esmo_mbc_0412]',citations:[],reimbursement:'covered_conditions_unverified',copay:null,
     reimbursement_reason:'급여 사유 한 문장.',reimbursement_citations:['hira_0128']},
    {index:1,therapy:'에베로리무스 + 엑세메스탄',guideline_source:'ESMO',evidence:null,tags:['CDK4/6 이후'],
     rationale:'추천 이유 한 문장. [esmo_mbc_0398]',citations:[],reimbursement:'covered',copay:null,
     reimbursement_reason:'급여 사유 한 문장.',reimbursement_citations:['hira_0127']},
    {index:2,therapy:'트라스투주맙 데룩스테칸',guideline_source:'ESMO',evidence:null,tags:['HER2 저발현'],
     rationale:'추천 이유 한 문장. [esmo_mbc_0455]',citations:[],reimbursement:'offlabel_approved',copay:null,
     reimbursement_reason:'급여 사유 한 문장.',reimbursement_citations:['hira_0139']}],
  chunks:{}};
['esmo_mbc_0412','esmo_mbc_0398','esmo_mbc_0455'].forEach(id=>EXAMPLE.chunks[id]={chunk_id:id,doc_type:'guideline'});
['hira_0128','hira_0127','hira_0139'].forEach(id=>EXAMPLE.chunks[id]={chunk_id:id,doc_type:'reimbursement'});

/* 급여 분류 이름은 팀 화면 2와 같게 (schemas/recommendation.json의 reimbursement 값) */
const REIMB={covered:['s-ok','급여 (조건 충족)'],covered_conditions_unverified:['s-wa','급여 (조건 확인 필요)'],
  offlabel_approved:['s-up','허가초과 인정 · 다학제적위원회 협의 필요'],no_criteria:['s-w','급여 기준 없음 (확인 필요)']};
const esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let REC=EXAMPLE;
const cite=id=>'<button type="button" class="cid" data-chunk="'+esc(id)+'">'+esc(id)+'</button>';
const withCites=t=>esc(t).replace(/\[([A-Za-z0-9_.:\-]+)\]/g,(m,id)=>REC.chunks[id]?cite(id):m);
CDSS.chunkSource=id=>REC.chunks[id]||{chunk_id:id};

function render(){
  const opts=REC.ranked.slice(0,REC.shown||5);
  document.getElementById('cands').innerHTML=opts.map((o,n)=>{const r=REIMB[o.reimbursement]||['s-w',o.reimbursement];
    return '<li class="cand"><span class="no">'+(n+1)+'</span><div class="cb">'
     +'<div class="cn"><b>'+esc(o.therapy)+'</b>'+(o.tags||[]).map(t=>'<span class="chip">'+esc(t)+'</span>').join('')+'</div>'
     +'<p class="why"><span class="k">추천 이유</span>'+withCites(o.rationale)+' '+(o.citations||[]).map(cite).join('')+'</p>'
     +'<p class="why"><span class="k">급여 사유</span>'+esc(o.reimbursement_reason)+' '+(o.reimbursement_citations||[]).map(cite).join('')+(o.copay?' · 본인부담 '+esc(o.copay):'')+'</p>'
     +'</div><div class="cr"><span class="st '+r[0]+'">'+esc(r[1])+'</span><span class="lv'+(o.evidence?' on':'')+'">'
     +esc([o.guideline_source,o.evidence||'근거 수준 (서버 값)'].filter(Boolean).join(' · '))+'</span></div></li>'}).join('');
  document.getElementById('pick').innerHTML=opts.map((o,n)=>'<label><input type="radio" name="p" value="'+n+'"'+(n?'':' checked')+'>추천안 '+(n+1)+' · '+esc(o.therapy)+'</label>').join('')
    +['현재 치료 유지','기타 (직접 처방)','보류'].map(v=>'<label><input type="radio" name="p" value="'+v+'">'+v+'</label>').join('');
  const cnt={};opts.forEach(o=>cnt[o.reimbursement]=(cnt[o.reimbursement]||0)+1);
  document.getElementById('rcount').innerHTML=Object.keys(REIMB).filter(k=>cnt[k]).map(k=>'<li class="'+(k==='covered'?'':k==='covered_conditions_unverified'?'w':'x')+'">'+REIMB[k][1]+'<span class="r">'+cnt[k]+'</span></li>').join('');
  document.getElementById('mode').textContent=REC.example?'가상 예시 · 실제 처방 권고 아님':(REC.recommendation&&REC.recommendation.model||'로컬 모델')+' · '+(REC.seconds||0)+'초';
}
render();

/* 팀 서버에 붙였을 때: ?case=…&version=… 이 있으면 서버 추천과 청크 원문으로 바꿈 */
const Q=Object.fromEntries(new URLSearchParams(location.search));
if(Q.case&&Q.version)fetch('/api/rec/status?case='+encodeURIComponent(Q.case)+'&version='+Q.version).then(r=>r.json()).then(st=>{if(st.stage==='done'){REC=st;render();restore()}}).catch(()=>{});

const pick=document.getElementById('pick'),adj=document.getElementById('adj'),memo=document.getElementById('memo');
function current(){const v=pick.querySelector('input:checked').value,o=/^\d+$/.test(v)?REC.ranked[+v]:null;
  return {o:o,label:o?'추천안 '+(+v+1)+' · '+o.therapy:v}}
function show(){const c=current(),st=document.getElementById('sel-st');document.getElementById('sel').textContent=c.label;
  if(c.o){const r=REIMB[c.o.reimbursement]||['s-w',c.o.reimbursement];st.hidden=false;st.className='st '+r[0];st.textContent=r[1]}else st.hidden=true}
pick.addEventListener('change',show);
function said(d){document.getElementById('saved').innerHTML=(d.status==='saved'?'<b style="color:var(--good)">선택 저장됨</b>':'<b>임시 저장됨</b>')+' · '+d.saved_at.replace('T',' ').slice(0,16)+(d.status==='saved'?' · <a href="report.html">리포트에 반영</a>':'')}
function restore(){const old=CDSS.loadDecision();if(!old){show();return}
  const r=[...pick.querySelectorAll('input')].find(x=>(/^\d+$/.test(x.value)?'추천안 '+(+x.value+1)+' · '+REC.ranked[+x.value].therapy:x.value)===old.choice);
  if(r)r.checked=true;adj.checked=old.adjunct_review;memo.value=old.memo;show();said(old)}
restore();
function save(status){const c=current(),o=c.o;
  said(CDSS.saveDecision({choice:c.label,therapy:o?o.therapy:null,reimbursement:o?(REIMB[o.reimbursement]||[0,o.reimbursement])[1]:null,
    citations:o?[...new Set([...(o.rationale.match(/\[([A-Za-z0-9_.:\-]+)\]/g)||[]).map(x=>x.slice(1,-1)),...(o.citations||[])])]:[],
    reimbursement_citations:o?(o.reimbursement_citations||[]):[],example:!!REC.example,
    adjunct_review:adj.checked,memo:memo.value.trim(),status:status,conditions:'확정 v1'}))}
document.getElementById('save-draft').addEventListener('click',()=>save('draft'));
document.getElementById('save').addEventListener('click',()=>save('saved'));"""


def build_rx_select():
    body = f"""    <div class="grid rs">
      <section class="card">
        {card_head("pill", "처방 후보", "근거 수준 순 → 급여", '<span class="st s-in" id="mode">가상 예시 · 실제 처방 권고 아님</span>')}
        <ol class="cands" id="cands"></ol>
        <p class="tnote">파란 근거 ID를 누르면 그 청크의 <b>원문</b>이 고치지 않은 그대로 열립니다. 문장마다 근거 ID가 붙습니다.</p>
        {src("ESMO 지침 청크 (판 · 소단원 · 쪽)", "심평원 공고 청크 (번호 · 시행일)", "검색 기준일")}
      </section>
      <div class="stack">
        <section class="card">
          {card_head("check", "의사 선택")}
          <div class="pickl" id="pick" role="radiogroup" aria-label="의사 선택"></div>
          <label class="chk"><input type="checkbox" id="adj"> 보조 약물 · 골 보호제 함께 검토</label>
          <textarea rows="2" id="memo" placeholder="메모 (선택)" aria-label="메모"></textarea>
        </section>
        <section class="card">
          {card_head("won", "급여 분류", "보이는 후보 기준")}
          <ul class="checks" id="rcount"></ul>
        </section>
      </div>
      <section class="card">
        {card_head("rx", "확정된 조건", "", '<a class="btn g" href="rx-confirm.html">고치기</a>')}
        <dl class="info">
          <dt>세팅</dt><dd>전이성 · 2차</dd><dt>아형</dt><dd>HR+ · HER2 저발현</dd><dt>폐경</dt><dd>폐경 후</dd>
          <dt>이전 치료</dt><dd>CDK4/6 억제제 + AI</dd><dt>NGS</dt><dd>PIK3CA 변이</dd><dt>이미지 모듈</dt><dd>결과 없음</dd>
        </dl>
        {src("확정 v1 · 날짜 · 확정자")}
      </section>
    </div>
    <div class="actionbar">
      <span class="todo">선택 <b style="color:var(--ink)" id="sel"></b><span class="st s-wa" id="sel-st"></span></span>
      <span class="sp"></span>
      <span class="todo" id="saved" role="status"></span>
      <button class="btn g" id="save-draft">임시 저장</button><button class="btn p" id="save">선택 저장</button>
    </div>"""
    style = """
.rs{grid-template-columns:minmax(0,1.7fr) minmax(0,1fr) minmax(0,.9fr);align-items:start}
.cands{list-style:none;margin:0;padding:0}
.cand{display:grid;grid-template-columns:34px minmax(0,1fr) auto;gap:14px;align-items:start;padding:12px 0;border-bottom:1px solid var(--line)}
.cand:first-child{padding-top:4px}
.no{width:30px;height:30px;display:grid;place-items:center;background:var(--top);color:#fff;font-weight:800;border-radius:3px}
.cand:first-child .no{background:var(--blue)}
.cn{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.cn .chip{padding:1px 8px}
.cn b{font-size:16px;font-weight:800;margin-right:4px}
.why{margin:5px 0 0;font-size:13px;color:var(--ink2)}
.why .k{display:inline-block;min-width:56px;color:var(--muted);font-weight:700;margin-right:6px}
.cid{border:1px solid var(--blue-pale);background:var(--blue-soft);color:var(--blue);font:12px ui-monospace,Consolas,monospace;padding:1px 6px;border-radius:3px;cursor:pointer;margin-left:4px}
.cid:hover{border-color:var(--blue)}
.cr{display:flex;flex-direction:column;align-items:flex-end;gap:6px;max-width:210px}
.cr .st{white-space:normal;text-align:right}
.lv{font-size:13px;color:var(--muted);border:1px dashed var(--line);padding:1px 8px;border-radius:3px;white-space:nowrap}
.lv.on{border-style:solid;color:var(--ink);font-weight:700}
.pickl{display:flex;flex-direction:column;gap:2px;margin-bottom:10px}
.pickl label{display:flex;gap:8px;align-items:center;padding:7px 10px;border:1px solid transparent;border-radius:var(--r);font-size:13px;cursor:pointer}
.pickl label:has(input:checked){border-color:var(--blue);background:var(--blue-soft);font-weight:700}
input[type=radio],input[type=checkbox]{accent-color:var(--blue)}
.chk{display:flex;gap:8px;align-items:center;font-size:13px;margin-bottom:8px}
textarea{width:100%;border:1px solid var(--line);border-radius:var(--r);padding:8px 10px;font-size:13px;resize:vertical}
@media(max-width:600px){.cand{grid-template-columns:30px minmax(0,1fr)}.cr{grid-column:2;align-items:flex-start;flex-direction:row;flex-wrap:wrap;max-width:none}.cr .st{text-align:left}}"""
    page("rx-select.html", "처방 추천 &gt; 2 처방 선택 &gt; BC-0427 · 여 · 54 · 전이성 2차 · HR+ / HER2 저발현 · 폐경 후",
         '<button class="btn">리포트에 담기</button>',
         "처방 후보 3개 · 의사 선택을 기다립니다", "모듈 4 · 처방 추천 · 2단계 처방 선택",
         steps(2), body, style, RX_JS, after_main=DIALOG)


# ================================================================ 통합 리포트
def report_kpis(view, kpis):
    return "\n".join(f"""      <section class="card kpi o1" data-view="{view}"{i}>
        <div class="ch"><span class="ico n">{n}</span><h2>{t}</h2><span class="sp"></span><span class="st {c}" data-f="st">{st}</span></div>
        <div class="big num">{v}</div><p data-f="p">{d}</p>
        <div class="src"><span data-f="src">{s}</span><a href="{h}">결과 화면</a></div>
      </section>""" for n, t, c, st, v, d, s, h, i in kpis)


def build_report():
    """처방 시점별 리포트 두 개 (S6 보조요법, S3 치료 계획). 탭이나 이력을 누르면 바뀐다."""
    s6 = report_kpis("S6", [
        ("1", "원격 재발 위험", "s-up", "고위험", "18<small>%</small>", "10년 원격 재발 확률 · Oncotype 검사 고려", "재발 위험 결과 · 날짜", "recurrence.html", ""),
        ("2", "유사 환자", "s-in", "권고 아님", "1<small>/5명</small>", "원격 재발 · 항암+내분비 0/2 · 내분비 단독 1/3", "유사 환자 결과 · 날짜", "similar-patients.html", ""),
        ("3", "보조요법 후보", "s-w", "의사 선택 전", "3<small>개</small>", "후보마다 급여 분류", "처방 결정 · 날짜", "rx-select.html", ' id="k-rx"'),
    ])
    s3 = report_kpis("S3", [
        ("1", "림프절 전이", "s-hi", "N+ 쪽", "42<small>%</small>", "N+ 확률 · 기준선 25% 초과 · 영상 cN0과 어긋남", "림프절 전이 결과 · 날짜", "lymph-node.html", ""),
        ("2", "처방 조건", "s-wa", "확인 필요", "1<small>건</small>", "빈 값 · 폐경 상태", "처방 조건 확정 · 날짜", "rx-confirm.html", ""),
        ("3", "처방 후보", "s-w", "의사 선택 전", "3<small>개</small>", "후보마다 급여 분류", "처방 결정 · 날짜", "rx-select.html", ""),
    ])
    body = f"""    <div class="grid rp">
{s6}
{s3}
      <section class="card sum o2" data-view="S6">
        {card_head("text", "요약", "LLM이 위 결과 안에서만 문장을 만듭니다")}
        <p class="lead">요약 문장이 들어갑니다. 문장마다 어느 결과에서 왔는지 표시합니다. <sup>1</sup> <sup>2</sup> <sup>3</sup></p>
        {src("재발 위험 · 유사 환자 · 처방 선택 결과 파일", "요약 모델 · 버전")}
      </section>
      <section class="card sum o2" data-view="S3">
        {card_head("text", "요약", "LLM이 위 결과 안에서만 문장을 만듭니다")}
        <p class="lead">요약 문장이 들어갑니다. 문장마다 어느 결과에서 왔는지 표시합니다. <sup>1</sup> <sup>2</sup> <sup>3</sup></p>
        {src("림프절 전이 · 처방 조건 · 처방 후보 결과 파일", "요약 모델 · 버전")}
      </section>
      <section class="card o3" data-view="S6">
        {card_head("user", "환자 정보", "S6 시점 · 예시 데이터")}
        {patient([("병기", "pT1c N0"), ("아형", "HR+/HER2−"), ("현재 단계", "S6 보조 항암 결정")])}
      </section>
      <section class="card o3" data-view="S3">
        {card_head("user", "환자 정보", "S3 시점 · 예시 데이터")}
        {patient([("병기", "cT1c N0"), ("아형", "HR+/HER2−"), ("현재 단계", "S3 치료 계획")])}
      </section>
      <section class="card sum o4" id="c-rx" data-view="S6">
        {card_head("check", "처방 선택", "처방 선택 화면에서 저장한 의사 결정", '<a class="btn g" href="rx-select.html">고치기</a>')}
        <div id="rx-none" class="note"><b>아직 저장 전</b>처방 선택 화면에서 <a href="rx-select.html">선택 저장</a>을 누르면 여기에 들어오고, 리포트를 저장할 때 같이 저장됩니다.</div>
        <dl class="info" id="rx-dl" hidden>
          <dt>선택</dt><dd data-f="choice"></dd>
          <dt>급여 분류</dt><dd data-f="reimb"></dd>
          <dt>보조 약물 · 골 보호제</dt><dd data-f="adj"></dd>
          <dt>메모</dt><dd data-f="memo"></dd>
          <dt>근거</dt><dd data-f="cites"></dd>
          <dt>근거 조건</dt><dd data-f="cond"></dd>
          <dt>저장</dt><dd data-f="when" class="num"></dd>
        </dl>
      </section>
      <section class="card sum o4" data-view="S3">
        {card_head("warn", "이 시점에 확인할 일")}
        <ul class="checks">
          <li class="w"><span><b>림프절</b> · 영상 cN0과 모델 N+ 쪽이 어긋남 · 겨드랑이 초음파 재확인과 수술 범위 계획에 참고</span><a class="r" href="lymph-node.html">열기</a></li>
          <li class="w"><span><b>처방 조건</b> · 폐경 상태가 차트에 없음</span><a class="r" href="rx-confirm.html">고르기</a></li>
          <li class="x"><span><b>수술 후 pN</b> · 병리 보고서 대기, 들어오면 자동 비교</span><span class="r">대기</span></li>
        </ul>
      </section>
      <section class="card o5">
        {card_head("clock", "리포트 이력", "누르면 그 리포트로")}
        <ul class="checks hist" id="hist">
          <li class="x" data-go="S6" tabindex="0" role="button"><span><b class="num">2026-11-09</b> · S6 보조요법</span><span class="r">생성</span></li>
          <li class="x" data-go="S3" tabindex="0" role="button"><span><b class="num">2026-10-12</b> · S3 치료 계획</span><span class="r">생성</span></li>
        </ul>
      </section>
      <section class="card full o6" data-view="S6">
        {card_head("list", "결과 목록")}
        <div class="tw"><table>
          <thead><tr><th>항목</th><th class="l">핵심 결과</th><th>판정</th><th class="l">출처</th></tr></thead>
          <tbody>
            <tr><td>1 원격 재발 위험</td><td class="l">10년 18% · Oncotype 검사 고려</td><td><span class="st s-up">고위험</span></td><td class="l">재발 위험 결과 · 날짜</td></tr>
            <tr><td>2 유사 환자</td><td class="l wrap">같은 조건 5명 · 항암+내분비 2명 무재발 · 내분비 단독 1명 재발</td><td><span class="st s-in">권고 아님</span></td><td class="l">유사 환자 결과 · 날짜</td></tr>
            <tr id="t-rx"><td>3 보조요법</td><td class="l" data-f="p">후보 3개 · 후보마다 급여 분류</td><td><span class="st s-w" data-f="st">선택 전</span></td><td class="l" data-f="src">처방 결정 · 날짜</td></tr>
          </tbody>
        </table></div>
      </section>
      <section class="card full o6" data-view="S3">
        {card_head("list", "결과 목록")}
        <div class="tw"><table>
          <thead><tr><th>항목</th><th class="l">핵심 결과</th><th>판정</th><th class="l">출처</th></tr></thead>
          <tbody>
            <tr><td>1 림프절 전이</td><td class="l">N+ 확률 42% · 기준선 25%보다 17%p 높음</td><td><span class="st s-hi">N+ 쪽</span></td><td class="l">림프절 전이 결과 · 날짜</td></tr>
            <tr><td>2 처방 조건</td><td class="l">빈 값 1건 · 폐경 상태</td><td><span class="st s-wa">확인 필요</span></td><td class="l">처방 조건 확정 · 날짜</td></tr>
            <tr><td>3 처방 후보</td><td class="l">후보 3개 · 후보마다 급여 분류</td><td><span class="st s-w">선택 전</span></td><td class="l">처방 결정 · 날짜</td></tr>
          </tbody>
        </table></div>
      </section>
    </div>"""
    style = """
.rp{grid-template-columns:repeat(3,minmax(0,1fr))}
.sum{grid-column:1/3}
.full{grid-column:1/4}
.o1{order:1}.o2{order:2}.o3{order:3}.o4{order:4}.o5{order:5}.o6{order:6}
.hist li[data-go]{cursor:pointer;padding-left:6px;padding-right:6px;border-radius:3px}
.hist li[data-go]:hover{background:var(--head)}
.hist li.on{background:var(--blue-soft)}.hist li.on b{color:var(--top)}
.kpi .big{font-size:34px;font-weight:800;letter-spacing:-.02em;margin-top:4px}
.kpi .big small{font-size:15px;color:var(--muted);margin-left:2px;font-weight:600}
.kpi p{margin:2px 0 0;font-size:13px;color:var(--ink2)}
.kpi .src a{margin-left:auto}
.lead{margin:0;font-size:15px;line-height:1.7}
.lead sup{display:inline-grid;place-items:center;width:18px;height:18px;background:var(--blue);color:#fff;font-size:11px;font-weight:700;border-radius:2px;vertical-align:2px}
#rx-dl{grid-template-columns:150px minmax(0,1fr)}
.cid{border:1px solid var(--blue-pale);background:var(--blue-soft);color:var(--blue);font:12px ui-monospace,Consolas,monospace;padding:1px 6px;border-radius:3px;cursor:pointer}
@media print{.kpi .src a,#c-rx .btn{display:none}}"""
    script = r"""
/* 처방 선택 화면에서 저장한 결정을 리포트에 넣음 */
const d=CDSS.loadDecision(),fmt=t=>t.replace('T',' ').slice(0,16);
if(d){
  const saved=d.status==='saved',st=saved?['s-ok','선택 저장됨']:['s-wa','임시 저장'];
  document.getElementById('rx-none').hidden=true;const dl=document.getElementById('rx-dl');dl.hidden=false;
  const f=(k,v)=>dl.querySelector('[data-f='+k+']').textContent=v;
  f('choice',d.choice);f('reimb',d.reimbursement||'해당 없음');f('adj',d.adjunct_review?'함께 검토':'검토 안 함');f('memo',d.memo||'—');f('cond',d.conditions);
  dl.querySelector('[data-f=cites]').innerHTML=[...(d.citations||[]),...(d.reimbursement_citations||[])].map(id=>'<button type="button" class="cid" data-chunk="'+id+'">'+id+'</button>').join(' ')||'—';f('when',fmt(d.saved_at)+' · '+d.by+(saved?'':' · 임시 저장'));
  ['k-rx','t-rx'].forEach(id=>{const c=document.getElementById(id);const s=c.querySelector('[data-f=st]');s.className='st '+st[0];s.textContent=st[1];
    c.querySelector('[data-f=p]').textContent=d.choice+(d.reimbursement?' · '+d.reimbursement:'');c.querySelector('[data-f=src]').textContent='처방 결정 · '+fmt(d.saved_at)});
}
/* 시점별 리포트: 탭이나 이력을 누르면 바뀜 */
const VIEWS={S6:{tab:'S6 보조요법',mod:'S6 보조요법 · 생성 2026-11-09 14:02 · 결과 3건'},S3:{tab:'S3 치료 계획',mod:'S3 치료 계획 · 생성 2026-10-12 · 결과 3건'}};
let CUR='S6';
const tabs=document.getElementById('rtab'),hist=document.getElementById('hist');
function view(k){CUR=k;
  document.querySelectorAll('[data-view]').forEach(c=>c.hidden=c.dataset.view!==k);
  document.querySelector('.title .mod').textContent=VIEWS[k].mod;
  tabs.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.textContent===VIEWS[k].tab));
  hist.querySelectorAll('li').forEach(li=>li.classList.toggle('on',li.dataset.go===k))}
tabs.addEventListener('pick',e=>view(Object.keys(VIEWS).find(k=>VIEWS[k].tab===e.detail.textContent)));
hist.addEventListener('click',e=>{const li=e.target.closest('[data-go]');if(li)view(li.dataset.go)});
hist.addEventListener('keydown',e=>{const li=e.target.closest('[data-go]');if(li&&(e.key==='Enter'||e.key===' ')){e.preventDefault();view(li.dataset.go)}});
view(new URLSearchParams(location.search).get('v')==='S3'?'S3':'S6');

/* 리포트 저장: S6은 처방 선택을 같이 담아 이력에 남김 */
function row(r){const li=document.createElement('li');li.className='x';li.dataset.go=r.view||'S6';li.tabIndex=0;li.setAttribute('role','button');
  li.innerHTML='<span><b class="num">'+fmt(r.saved_at)+'</b> · '+esc(r.kind)+' · '+(r.decision?'처방 선택 포함':'처방 선택 전')+'</span><span class="r">저장</span>';hist.prepend(li)}
const esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
CDSS.reports().forEach(row);
document.getElementById('save-report').addEventListener('click',()=>{
  const dec=CUR==='S6'?d:null;
  if(CUR==='S6'&&!d&&!confirm('처방 선택이 아직 저장되지 않았어요. 선택 없이 리포트를 저장할까요?'))return;
  row(CDSS.saveReport({view:CUR,kind:VIEWS[CUR].tab,results:[...document.querySelectorAll('[data-view='+CUR+'] tbody tr')].map(tr=>tr.cells[0].textContent+' · '+tr.cells[1].textContent),decision:dec}));view(CUR)});"""
    page("report.html", "리포트 &gt; BC-0427 · 여 · 54 · 침윤성 유관암 · pT1c N0 · HR+ / HER2−",
         '<button class="btn" onclick="print()">인쇄</button><button class="btn" onclick="print()">PDF로 저장</button><button class="btn p" id="save-report">리포트 저장</button>',
         "통합 리포트", "S6 보조요법 · 생성 2026-11-09 14:02 · 결과 3건",
         tabs("S6 보조요법", "S3 치료 계획", gid="rtab"), body, style, script, after_main=DIALOG)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for f in (build_index, build_lymph, build_recurrence, build_similar, build_rx_confirm, build_rx_select, build_report):
        f()
    print("console/ 화면", len(PAGES), "개를 만들었어요:", ", ".join(PAGES))

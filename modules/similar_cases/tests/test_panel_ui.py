"""화면 검수: web/modules/similar_cases/panel.js가 결과 JSON 값을 그대로 보여 주는지 (값을 지어내지 않는지).

이 PC의 Chrome(또는 Edge)을 화면 없이 띄워 실제 panel.js · 공용 ui.js로 결과를 그린 뒤, 보이는 글자를 결과 값과 맞춰 본다.
브라우저가 없으면 건너뛴다. 결과는 레포의 검색 DB로 모듈을 돌려 만든다 (환자 차트 · 대응표는 쓰지 않음).
"""
import copy
import functools
import html
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import threading
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
WEB = Path(os.environ.get("SC_WEB_DIR") or HERE.parents[1] / "web")   # 다른 화면 사본을 검사할 때만 바꿈
BROWSERS = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]
BROWSER = next((p for p in BROWSERS if p.is_file()), None) or next(
    (Path(w) for w in map(shutil.which, ["google-chrome", "chromium", "chromium-browser", "chrome"]) if w), None)
pytestmark = pytest.mark.skipif(BROWSER is None, reason="Chrome · Edge 없음")

spec = importlib.util.spec_from_file_location("sc_audit_ui", HERE / "scripts" / "audit_results.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

# 패널을 그리고, 보이는 글자를 부분별로 모아 #report에 JSON으로 적는다. 순위별 보기는 버튼을 하나씩 눌러 모은다
HARNESS = """<!doctype html><meta charset="utf-8"><div id="root" data-module="similar_cases"></div><pre id="report"></pre>
<script type="module">
import * as ui from "./shared/ui.js";
import { mount } from "./panel.js";
const rep = document.getElementById("report");
try {
  const root = document.getElementById("root");
  root.innerHTML = await (await fetch("panel.html")).text();
  const result = await (await fetch("result.json")).json();
  const patient = await (await fetch("patient.json")).json();
  await mount(root, { patient, ui, run: async () => result, results: async () => ({ similar_cases: result }) });
  const t = (e) => (e ? e.textContent.replace(/\\s+/g, " ").trim() : null);
  const all = (sel, base = root) => [...base.querySelectorAll(sel)];
  const block = (a) => ({ rank: t(a.querySelector(".sc-rank")), id: t(a.querySelector(".sc-nm")), name: t(a.querySelector(".sc-nm2")),
    sim: t(a.querySelector(".sc-simv")), who: t(a.querySelector(".sc-who")),
    chips: all(".sc-flow", a).map((f) => all(".sc-drug", f).map(t)), dd: all("dd", a).map(t), notes: t(a.querySelector(".warn")) });
  const ranks = [];
  for (const b of all(".sc-rankbar button")) { b.click(); ranks.push({ button: t(b), rec: b.classList.contains("rec"), ...block(root.querySelector(".sc-rankview .sc-pt")) }); }
  rep.textContent = JSON.stringify({
    title: t(root.querySelector(".cx-title h1")), big: t(root.querySelector(".sc-big")), how: all(".sc-how li").map(t),
    people: all(".sc-people g.p").map((g) => ({ rank: t(g.querySelector("text")), id: t(g.querySelector("text.nm")), rec: g.classList.contains("rec") })),
    dbar: all(".sc-dbar").map((d) => ({ name: t(d.querySelector(".nm")), n: t(d.querySelector("b")) })),
    top: all(".sc-top .sc-pt").map(block), ranks,
    split: Object.fromEntries(all(".sc-col").map((c) => [c.classList.contains("rec") ? "rec" : "ok",
      all("li", c).map((li) => ({ rank: t(li.querySelector(".sc-rank")), id: t(li.querySelector(".sc-rank .sc-nm2")),
        chips: all(".sc-drug", li).map(t), years: t(li.querySelector(".sc-meta2 .num")) }))])),
    follow: all(".sc-fu text.lab").map((x) => all("tspan", x).map(t)),
    feats: all(".sc-fb").map((f) => [t(f.querySelector("span")), t(f.querySelector("b"))]),
    explain: t(root.querySelector(".sc-explain")), body: root.innerText });
} catch (e) { rep.textContent = JSON.stringify({ error: String(e && e.stack || e) }); }
</script>"""


def render(tmp_path, result, patient):
    """결과를 실제 패널로 그려 보이는 글자를 돌려 줌"""
    site = tmp_path / "site"
    (site / "shared").mkdir(parents=True)
    shutil.copy(WEB / "shared" / "ui.js", site / "shared" / "ui.js")
    for f in ("panel.js", "panel.html"):
        shutil.copy(WEB / "modules" / "similar_cases" / f, site / f)
    (site / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    (site / "patient.json").write_text(json.dumps(patient, ensure_ascii=False), encoding="utf-8")
    (site / "index.html").write_text(HARNESS, encoding="utf-8")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    Quiet.extensions_map = {**Quiet.extensions_map, ".js": "text/javascript"}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = subprocess.run([str(BROWSER), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                              f"--user-data-dir={tmp_path / 'profile'}", "--virtual-time-budget=15000", "--dump-dom",
                              f"http://127.0.0.1:{srv.server_address[1]}/index.html"],
                             capture_output=True, timeout=120)
    finally:
        srv.shutdown()
    m = re.search(r'<pre id="report">(.*?)</pre>', out.stdout.decode("utf-8", "replace"), re.S)
    assert m and m.group(1).strip(), f"패널을 그리지 못함: {out.stderr.decode('utf-8', 'replace')[-500:]}"
    rep = json.loads(html.unescape(m.group(1)))
    assert "error" not in rep, rep.get("error")
    return rep


def id_of(n):
    return n.get("vh_ref") or n["patient_ref"]


def short_name(n):
    c = n["clinical"]
    return " ".join(x for x in [f"{c['age']}세" if c["age"] is not None else None, c["pt"], c["pn"]] if x)


def outcome_text(o):
    y = o["followup_years"]
    if o["recurrence"]:
        return "재발" if y is None else f"{y}년에 재발"
    return "재발 없음" if y is None else f"재발 없음 · {y}년 추적"


def chips(text):
    return [] if not text or text == "기록 없음" else text.split(" → ")


def check_block(b, n):
    """환자 한 명 칸: 순위 · 번호 · 나이/병기 · 유사도 · 조직형 · 받은 약 · 방사선 · 결과 · 재발 후 약 · 주의"""
    assert b["rank"] == f"{n['rank']}위"
    assert b["id"] == id_of(n)
    assert (b["name"] or "") == short_name(n)
    assert b["sim"] == (None if n["similarity"] is None else f"유사도 {n['similarity']:.2f}")
    assert b["who"] == n["clinical"]["histology"]
    t = n["treatment"]
    assert b["chips"] == [c for c in (chips(t["adjuvant"]), chips(t["after_recurrence"])) if c]   # 약 칩 = 결과의 약 문자열 그대로
    assert b["dd"][0] == ("→".join(chips(t["adjuvant"])) or "기록 없음")
    assert b["dd"][1] == ("받음" if t["radiation"] else "기록 없음")
    assert b["dd"][2].startswith(outcome_text(n["outcome"]))
    assert ("사망" in b["dd"][2]) == (n["outcome"]["alive"] is False)
    if t["after_recurrence"]:
        assert b["dd"][3] == "→".join(chips(t["after_recurrence"]))
    else:
        assert len(b["dd"]) == 3
    assert b["notes"] == (" · ".join(n["notes"]) if n["notes"] else None)


def check_panel(rep, res, patient):
    d = res["data"]
    ns, s, q, p = d["neighbors"], d["summary"], d["query"], d["pool_summary"]
    rec = [n for n in ns if n["outcome"]["recurrence"]]
    assert rep["title"] == f"비슷한 환자 {len(ns)}명 중 {len(rec)}명이 재발했습니다"
    assert rep["big"] == f"{len(rec)} / {len(ns)}명"
    assert rep["how"][0].endswith(f"{q['candidates']}명")
    assert f"{len(ns)}명" in rep["how"][1] and d["input"]["basis"] in rep["how"][1]
    # 사람 그림: 순위 · 번호 · 재발 색
    assert [(x["rank"], x["id"], x["rec"]) for x in rep["people"]] == \
        [(f"{n['rank']}위", id_of(n), n["outcome"]["recurrence"]) for n in ns]
    # 많이 받은 약: 결과에 있는 약 이름만, 사람 수는 결과에서 센 수
    count = Counter(x for n in ns for x in dict.fromkeys(audit._drug_names(n["treatment"]["adjuvant"])))
    assert rep["dbar"], "약 막대 없음"
    for bar in rep["dbar"]:
        assert bar["name"] in count, f"결과에 없는 약 이름: {bar['name']}"
        assert bar["n"] == f"{count[bar['name']]}명"
    assert [b["name"] for b in rep["dbar"]] == [k for k, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))][:6]
    # 가장 비슷한 3명 · 순위별 보기 (버튼 이름은 그대로 "N위")
    assert len(rep["top"]) == min(3, len(ns))
    for b, n in zip(rep["top"], ns):
        check_block(b, n)
    assert [(r["button"], r["rec"]) for r in rep["ranks"]] == [(f"{n['rank']}위", n["outcome"]["recurrence"]) for n in ns]
    for b, n in zip(rep["ranks"], ns):
        check_block(b, n)
    # 재발 / 재발 없음 나눠 보기
    for key, group in (("rec", rec), ("ok", [n for n in ns if not n["outcome"]["recurrence"]])):
        rows = rep["split"].get(key, [])
        assert [(r["rank"], r["id"]) for r in rows] == [(f"{n['rank']}위{id_of(n)}", id_of(n)) for n in group]
        for r, n in zip(rows, group):
            assert r["chips"] == chips(n["treatment"]["adjuvant"])
            assert (r["years"] or "") == ("" if n["outcome"]["followup_years"] is None else f"{n['outcome']['followup_years']}년")
    # 참고 자료: 치료 현황 숫자 · 타임라인 이름
    want = {"항암": "chemo", "내분비": "hormone", "HER2 표적": "her2_targeted", "방사선": "radiation", "재발": "recurrence"}
    assert [(a, b) for a, b in rep["feats"]] == [(k, f"{s.get(v, 0)}/{s['neighbors']}") for k, v in want.items()]
    assert f"TCGA 환자 {p['patients']}명" in rep["explain"]
    assert rep["follow"] == [[f"{n['rank']}위", id_of(n)] for n in ns if n["outcome"]["followup_years"] is not None]
    # 빈 값이 글자로 새지 않음
    for bad in ("undefined", "null", "NaN", "[object Object]"):
        assert bad not in rep["body"], f"화면에 '{bad}'"


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    spec2 = importlib.util.spec_from_file_location("sc_module_ui", HERE / "module.py")
    mod = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mod)
    mod.SOURCE_MAP = tmp_path_factory.mktemp("nomap") / "none.csv"     # 대응표 없이 (TCGA 번호로 보임)
    patient = {"id": "VH-UI1", "source": "TCGA", "subtype": "HR+/HER2−", "age": 58, "pt": "T2", "pn": "N1a",
               "histology": "침윤성 유관암(IDC)"}
    res = mod.run(patient, {})
    res.update(module="similar_cases", patient_id="VH-UI1", created_at="2026-12-17T00:00:00+09:00")
    ns = res["data"]["neighbors"]
    ns[0]["vh_ref"], ns[2]["vh_ref"] = "VH-T0001", "VH-T0002"          # VH 번호가 있으면 그 번호로
    return res, patient


def test_panel_shows_result_values(tmp_path, result):
    res, patient = result
    check_panel(render(tmp_path, res, patient), res, patient)


def test_panel_with_missing_values(tmp_path, result):
    """값이 없으면 지어내지 않고 비워 두거나 '기록 없음'으로"""
    res, patient = copy.deepcopy(result[0]), result[1]
    d = res["data"]
    n0, n1 = d["neighbors"][0], d["neighbors"][1]
    n0["clinical"].update(age=None, pt=None, histology=None)
    n0["treatment"].update(adjuvant="기록 없음", after_recurrence="", timeline=[], chemo=False, hormone=False,
                           her2_targeted=False, radiation=False)
    n0["outcome"].update(followup_years=None, alive=None)
    n0["notes"] = []
    n0["vh_ref"] = None
    n1["treatment"]["adjuvant"] = "cyclophosphamide + docetaxel (날짜 없음: anastrozole)"   # 괄호 앞도 끊는지 (12/17)
    n1["similarity"] = 0.8123
    n1["outcome"].update(recurrence=True, followup_years=2.3, alive=False)
    n1["treatment"]["after_recurrence"] = "capecitabine"
    ns = d["neighbors"]
    d["summary"].update({k: sum(bool(n["treatment"][k]) for n in ns) for k in ("chemo", "hormone", "her2_targeted", "radiation")})
    d["summary"]["recurrence"] = sum(n["outcome"]["recurrence"] for n in ns)
    rep = render(tmp_path, res, patient)
    check_panel(rep, res, patient)
    top0 = rep["top"][0]
    assert top0["dd"][0] == "기록 없음" and top0["name"] == (n0["clinical"]["pn"] or "") and top0["who"] is None
    assert top0["id"] == n0["patient_ref"]                              # VH 번호가 없으면 TCGA 번호
    assert top0["dd"][2] == "재발 없음"                                   # 추적 기간 없으면 년수를 만들지 않음
    assert "docetaxel anastrozole" not in json.dumps(rep["dbar"])

"""통합 리포트: 앞 모듈 결과 → 모듈마다 한 칸. 가짜 결과만 씀 (python -m pytest modules/report/tests)."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("report_module", Path(__file__).resolve().parents[1] / "module.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

BCNB = {"id": "VH-B0026", "source": "BCNB", "age": 50, "subtype": "HR+/HER2-"}
TCGA = {"id": "VH-T0001", "source": "TCGA", "age": 60, "subtype": "HR+/HER2-"}


def ln(p, label):
    rec = {"p_node_positive": p, "risk_label": label, "threshold": 0.353, "alert": "영상 N0이지만 전이 의심",
           "bin_note": "전이 개수는 구분하지 못함", "slide_image": {"note": "빨강 = 전이 확률을 올린 곳, 파랑 = 내린 곳 (설명용 · 진단 근거 아님). 색 진하기는 이 슬라이드 안에서만 비교"},
           "model_version": "m2", "disclaimer": "연구용", "powered_by": "Powered by GenBio AI"}
    return {"summary": "s", "created_at": "2026-12-09T10:00:00+09:00",
            "data": {"status": "ok", "bcnb_id": "BCNB-26", "result": rec, "images": {"slide": "data:image/png;base64,AA=="},
                     "warnings": []}}


def by_module(out):
    return {s["module"]: s for s in out["data"]["sections"]}


def test_nothing_run():
    out = report.run(TCGA, {})
    s = by_module(out)
    assert out["summary"] == "아직 실행한 모듈이 없음"
    assert s["lymph_node"]["state"] == "off"
    assert s["lymph_node"]["headline"] == "해당 없음 · 생검 단계(BCNB) 환자만"
    assert s["recurrence"]["state"] == "not_run"
    assert out["data"]["module_summaries"] == {}


def test_lymph_node_high():
    s = by_module(report.run(BCNB, {"lymph_node": ln(0.62, "전이 의심")}))["lymph_node"]
    assert s["state"] == "ok" and s["tone"] == "danger"
    assert s["headline"] == "전이 의심 · 전이 확률 62%"
    assert "영상 N0이지만 전이 의심" in s["lines"][1]
    assert "Powered by GenBio AI" in s["source"]
    assert s["image"]["uri"].startswith("data:image/png")
    assert s["image"]["caption"] == ["빨강 = 전이 확률을 올린 곳", "파랑 = 내린 곳 (설명용 · 진단 근거 아님)",
                                     "색 진하기는 이 슬라이드 안에서만 비교"]
    assert not any("전이 개수" in c for c in s["cautions"])  # 제공하지 않는 것은 적지 않음


def test_lymph_node_low_keeps_sentinel_caution():
    s = by_module(report.run(BCNB, {"lymph_node": ln(0.2, "전이 가능성 낮음")}))["lymph_node"]
    assert s["tone"] == "ok"
    assert "약 8명" in s["lines"][1] and "감시림프절" in s["lines"][1]


def test_lymph_node_no_result():
    r = {"summary": "예측 결과 없음", "data": {"status": "no_result", "reason": "결과 파일 없음"}}
    s = by_module(report.run(BCNB, {"lymph_node": r}))["lymph_node"]
    assert s["state"] == "no_result" and s["lines"] == ["결과 파일 없음"]


def test_other_modules():
    results = {
        "recurrence": {"summary": "x", "data": {"status": "ok", "warnings": [], "result": {
            "group": "high", "group_label": "고위험 (≥ 10%)", "prob_10y_distant": 0.153, "hazard_ratio_vs_low": 3.2,
            "top_genes": [{"gene": "MKI67"}], "disclaimer": "Oncotype 결과 아님", "model": {"name": "C2 H&E"}}}},
        "similar_cases": {"summary": "x", "data": {"query": {"subtype": "HR+/HER2-", "candidates": 300},
            "summary": {"neighbors": 10, "chemo": 6, "hormone": 9, "recurrence": 2}, "input": {"basis": "임상 조건 + 나이"}}},
        "prescription": {"summary": "x", "data": {"confirmed_version": 2, "decision": None, "out_of_scope_reason": None,
            "options": [{"rank": 1, "therapy": "AI + CDK4/6", "evidence": "I,A", "reimbursement": "급여"}]}},
    }
    s = by_module(report.run(TCGA, results))
    assert s["recurrence"]["tone"] == "danger" and "15.3%" in s["recurrence"]["headline"]
    assert s["similar_cases"]["headline"] == "비슷한 과거 환자 10명 · 재발 2명"
    assert "항암 6/10명" in s["similar_cases"]["lines"][1]
    assert s["prescription"]["headline"].startswith("후보 1안 · 1안 AI + CDK4/6")


def test_broken_result_does_not_break_report():
    s = by_module(report.run(BCNB, {"lymph_node": {"summary": "x", "data": {"status": "ok"}}}))["lymph_node"]
    assert s["state"] == "no_result" and s["headline"] == "결과를 읽지 못함"


def test_disabled_module_shows_sidebar_reason():
    s = by_module(report.run(dict(BCNB, neoadjuvant=True), {}))["recurrence"]
    assert s["state"] == "off" and s["headline"] == "해당 없음 · 선행항암 · 비활성"


def test_checks_only_patient_specific():
    """확인 필요: 이 환자 경고 · 빈칸 · 처방 선택 전만. 늘 붙는 안내문(disclaimer · bin_note)은 넣지 않음."""
    r = ln(0.6, "전이 의심")
    r["data"]["warnings"] = ["이 환자는 train 세트 환자라 결과가 실제보다 좋게 나올 수 있음"]
    presc = {"summary": "s", "data": {"confirmed_version": 1, "options": [{"rank": 1, "therapy": "A"}], "decision": None}}
    out = report.run({**BCNB, "histology": "—"}, {"lymph_node": r, "prescription": presc})
    texts = [(c["module"], c["text"]) for c in out["data"]["checks"]]
    assert ("patient", "빈칸: 조직형") in texts
    assert ("lymph_node", r["data"]["warnings"][0]) in texts
    assert ("prescription", "의사 선택 전 (처방 추천 화면 2)") in texts
    assert not any("연구용" in t or "전이 개수" in t for _, t in texts)


def test_checks_empty_when_all_fine():
    r = ln(0.2, "낮음")
    presc = {"summary": "s", "data": {"confirmed_version": 1, "options": [{"rank": 1, "therapy": "A"}],
                                      "decision": {"therapy": "A", "selected_rank": 1}}}
    sc = {"summary": "s", "data": {"query": {"subtype": "HR+/HER2-", "candidates": 5}, "summary": {"neighbors": 3}}}
    rc = {"summary": "s", "data": {"status": "ok", "result": {"prob_10y": 0.05}, "warnings": []}}
    out = report.run({**BCNB, "histology": "IDC"}, {"lymph_node": r, "prescription": presc, "similar_cases": sc, "recurrence": rc})
    assert out["data"]["checks"] == []


def test_section_keeps_module_created_at():
    s = by_module(report.run(BCNB, {"lymph_node": ln(0.62, "전이 의심")}))
    assert s["lymph_node"]["created_at"] == "2026-12-09T10:00:00+09:00"
    assert s["recurrence"]["created_at"] is None


def test_digest_collects_without_new_judgement():
    out = report.run({**BCNB, "sex": "female", "histology": "침윤성 유관암", "stage_label": "진단 · 생검", "neoadjuvant": True},
                     {"lymph_node": ln(0.62, "전이 의심")})
    dg = {x["label"]: x for x in out["data"]["digest"]}
    assert dg["환자"]["text"] == "50세 · 여성 · 침윤성 유관암 · HR+/HER2- · 진단 · 생검"
    assert dg["림프절 전이 예측"]["text"] == "전이 의심 · 전이 확률 62%"
    assert dg["림프절 전이 예측"]["note"] == "영상 N0이지만 전이 의심"        # 모듈 alert 그대로
    assert "해당 없음" not in dg                                          # 꺼진 모듈은 요약에 안 보임
    low = {x["label"]: x for x in report.run(BCNB, {"lymph_node": ln(0.2, "저위험")})["data"]["digest"]}
    assert "감시림프절" in low["림프절 전이 예측"]["note"]

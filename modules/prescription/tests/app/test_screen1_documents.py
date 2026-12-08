"""화면 1 왼쪽 보고서 목록: 날짜순, 전이일·재발일 (day)은 날짜만, 분자병리의 BRCA는 gBRCA1·gBRCA2로 맨 위에
(2026-12-07 A 요청).

실행 (team_project 폴더): python -m pytest tests/app/test_screen1_documents.py
"""
import json

from src.app.script import screen1 as s

FIX = s.ROOT / "tests" / "fixtures" / "virtual_charts"


def docs(case):
    ps = json.loads((FIX / case / "expected" / "patient_state.json").read_text(encoding="utf-8"))
    return s.documents((FIX / case / "chart.txt").read_text(encoding="utf-8"), ps)


def test_documents_in_date_order_undated_last():
    for case in ("VC-0116", "VC-0119"):
        dates = [d["doc_date"] for d in docs(case)]
        assert dates == sorted(dates, key=lambda x: (x is None, x or "")) and dates[-1] is None, (case, dates)


def test_day_values_show_date_only():
    vals = {v["label"]: v["raw"] for d in docs("VC-0116") for v in d["values"]}
    assert vals["전이일 (day)"] == vals["재발일 (day)"] == "2023.8.16"
    assert vals["전이 부위"] == "간·종격동 림프절 전이"     # 부위는 전이 부위 칸에 그대로
    de_novo = {v["label"]: v["raw"] for d in docs("VC-0108") for v in d["values"]}
    assert de_novo["전이일 (day)"] == "de novo"


def test_brca_rows_are_gbrca_on_top():
    mol = next(d for d in docs("VC-0116") if d["doc_type"] == "molecular")
    assert [(v["label"], v["raw"][:2]) for v in mol["values"]] == [("gBRCA1", "검출"), ("gBRCA2", "검출")]
    vh = s.ROOT / "data" / "virtual_hospital" / "tcga" / "charts" / "VH-T0001"
    ps = json.loads((vh / "expected" / "patient_state.json").read_text(encoding="utf-8"))
    mol = next(d for d in s.documents((vh / "chart.txt").read_text(encoding="utf-8"), ps) if d["doc_type"] == "molecular")
    labels = [v["label"] for v in mol["values"]]
    assert labels[:2] == ["gBRCA1", "gBRCA2"] and "BRCA1" not in labels and "PALB2" in labels


def test_prior_regimens_one_line_each_by_date():
    regs = [{"drugs": ["paclitaxel"], "setting": "adjuvant", "start_day": 124, "response": "unknown"},
            {"drugs": ["doxorubicin", "cyclophosphamide"], "setting": "adjuvant", "start_day": 40},
            {"drugs": ["palbociclib", "letrozole"], "setting": "palliative", "start_day": 900, "line_endocrine": 1,
             "response": "PD"}]
    assert s.summary("prior_regimens", regs, "2022-06-20").split("\n") == [
        "2022-07-30 doxorubicin+cyclophosphamide (보조요법)", "2022-10-22 paclitaxel (보조요법)",
        "2024-12-06 palbociclib+letrozole (고식요법, 내분비 1차, PD)"]
    assert s.summary("prior_regimens", regs[:1]) == "날짜 모름 paclitaxel (보조요법)"


def test_deemed_lines_are_line_evidence_not_rows():
    """심평원 차수 간주는 확인 칸이 아니라 차수 칸의 근거, 장기 위기 칸은 없다 (2026-12-07 A 결정)."""
    keys = [r[0] for r in s.ROWS]
    assert "deemed_lines" not in keys and "visceral_crisis" not in keys
    ps = json.loads((FIX / "VC-0112" / "expected" / "patient_state.json").read_text(encoding="utf-8"))
    draft = s.c.build_draft(ps, s.load_bm().assess(ps))
    why = s.reasons(ps, s.load_bm().assess(ps), draft)
    assert why["setting.line_chemo"].split("\n") == [
        "전이성 HR-/HER2+: 항암 차수 1L를 주 차수로",
        "근거: 1. 선행·보조요법에 anthracycline과 taxane이 모두 있음 (충족)",
        "2. 선행·보조요법 trastuzumab 종료 후 120일 뒤 전이 (기준 365일 이내) (충족)",
        "3. trastuzumab 포함 보조요법 trastuzumab 종료 후 120일 뒤 전이 (기준 183일 이내) (충족)"]
    assert why["setting.line_endocrine"].endswith("\n근거: 1. 보조 내분비요법 없음 (불충족)")
    # anthracycline 누적은 AI 줄에 1회 용량 · 주기 · 횟수 (2026-12-07 A 요청)
    assert why["anthracycline_cumulative"] == "doxorubicin 60 mg/m2 * q3w × 4회"


def test_report_values_shortened():
    """병리 보고서의 Allred score → Score, 성별·나이 구절(F/36)을 나눔 (2026-12-07 A 요청)."""
    vals = {v["label"]: v["raw"] for d in docs("VC-0116") for v in d["values"]}
    assert (vals["성별"], vals["나이"]) == ("F", "36")
    assert vals["ER"] == "ER : 음성, Score 0 (PS 0 + IS 0)"


def test_recurrence_type_shows_sites():
    """재발 유형 AI 줄에 전이된 부위 원문 (2026-12-07 A 요청). 처음 전이를 찾은 검사(30일 안)만, 국소 재발은 재발 기록."""
    def why(case):
        ps = json.loads((FIX / case / "expected" / "patient_state.json").read_text(encoding="utf-8"))
        br = s.load_bm().assess(ps)
        return s.reasons(ps, br, s.c.build_draft(ps, br))["recurrence_type"]
    assert why("VC-0112") == "폐, 간 다발성 전이"
    assert why("VC-0110") == "간 다발성 전이 / 골전이 (L3, Rt. 6th rib)"     # CT 뒤 뼈 스캔도
    assert why("VC-0113") == "간, 골 전이"                                  # 뒤의 진행 판독은 뺌
    assert why("VC-0109") == "흉벽 국소 재발"


def test_disease_reason_and_row_order():
    """병기 범주 AI 줄은 첫 마디 + 전이 부위, 차수·재발 칸은 이전 요법·누적·금기 뒤 (2026-12-07 A 요청)."""
    ps = json.loads((FIX / "VC-0112" / "expected" / "patient_state.json").read_text(encoding="utf-8"))
    br = s.load_bm().assess(ps)
    assert s.reasons(ps, br, s.c.build_draft(ps, br))["setting.disease"] == "진단 시 early, 이후 원격 전이 재발 / 전이 부위: 폐, 간"
    keys = [r[0] for r in s.ROWS]
    after = keys[keys.index("contraindicated_classes") + 1:keys.index("contraindicated_classes") + 5]
    assert after == ["setting.line_endocrine", "setting.line_chemo", "recurrence_type", "endocrine_relapse_12m"]


def test_post_neoadjuvant_has_no_pt_rows():
    """선행요법을 받은 환자의 수술 병기는 ypTNM이라 pT·pN·병리 크기 칸은 해당 없음 (2026-12-07)."""
    def applies(case):
        ps = json.loads((FIX / case / "expected" / "patient_state.json").read_text(encoding="utf-8"))
        br = s.load_bm().assess(ps)
        return {r["key"]: r["applies"] for r in s.rows(s.c.build_draft(ps, br)["items"])}
    neo, surgery_first = applies("VC-0105"), applies("VC-0102")
    assert [neo[k] for k in ("stage.pt", "stage.pn", "stage.p_size_mm", "stage.ypt")] == [False, False, False, True]
    assert surgery_first["stage.pt"] and surgery_first["stage.pn"]

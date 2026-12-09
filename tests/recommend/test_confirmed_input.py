"""화면 1 의사 확정값만으로 B 입력 만들기 (src/recommend/confirmed_input.py, handoff_confirmed_state_to_B.md §6 6번).
recommend()·make_conditions_checker()는 patient_state를 받지 않는다. 확정값이 질문지·마커 관문·급여 조건 판정·후처리 입력에
들어가는지, 확정값에 없는 칸은 patient_state로 채우지 않고 알 수 없음이 되는지 본다. B assess() 결과 중에서는 검사 권고
(tests_needed)만 받는다 (2026-12-07).
team_project 폴더에서 python -m pytest tests/recommend/test_confirmed_input.py
"""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from src.recommend import conditions_eval as ce
from src.recommend import postprocess as pp
from src.recommend.confirmed_input import biomarker_view, inputs, state_from_confirmed
from src.recommend.pipeline import _neoadjuvant_drugs, recommend
from src.recommend.prompt import patient_summary

ROOT = Path(__file__).resolve().parents[2]
CHARTS = ROOT / "tests" / "fixtures" / "virtual_charts"
CASES = sorted(p.parents[1].name for p in CHARTS.glob("*/expected/confirmed_state.json"))


def _bm():
    spec = importlib.util.spec_from_file_location("bm", ROOT / "src" / "biomarker" / "BM1_ER,PR,HER2,Ki_67,subtype.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BM = _bm()


def load(case):
    """(검사 권고 목록, 확정값). patient_state는 assess()의 검사 권고(tests_needed)에만 쓴다."""
    base = CHARTS / case / "expected"
    ps = json.loads((base / "patient_state.json").read_text(encoding="utf-8"))
    cs = json.loads((base / "confirmed_state.json").read_text(encoding="utf-8"))
    return BM.assess(ps).get("tests_needed") or [], cs


def change(cs, key, value, marker=False):
    """의사가 화면 1에서 한 칸을 바꾼 확정값 (system은 그대로, status changed)."""
    out = copy.deepcopy(cs)
    items = out["items"]["markers"] if marker else out["items"]
    items.setdefault(key, {"system": None})
    items[key].update(confirmed=value, status="changed")
    return out


def drop(cs, key):
    out = copy.deepcopy(cs)
    out["items"].pop(key, None)
    return out


def judge(field, op, value, tests, cs, of=None):
    """급여 조건 항목 하나를 make_conditions_checker와 같은 순서(inputs → with_confirmed)로 판정."""
    state, br2 = inputs(cs, tests)
    item = {"field": field, "op": op, "value": value, "text": field, **({"of": of} if of else {})}
    return ce.evaluate_item(item, ce.with_confirmed(state, cs), br2)


@pytest.mark.parametrize("case", CASES)
def test_inputs_follow_confirmed(case):
    """정답 확정값의 아형·병기 범주가 B 입력에 그대로 들어가고, 검사 권고는 받은 목록 그대로다."""
    tests, cs = load(case)
    before = json.dumps(tests, sort_keys=True)
    state, br2 = inputs(cs, tests)
    assert json.dumps(tests, sort_keys=True) == before
    items = cs["items"]
    assert br2["subtype"] == items["subtype"]["confirmed"]
    assert br2["setting"]["disease"] == items["setting.disease"]["confirmed"]
    assert br2["tests_needed"] == tests
    # B 규칙의 설명 문장은 넘기지 않는다 (확정값만)
    assert {r["reason"] for r in br2["records"]} <= {"화면 1 의사 확정값"}
    assert patient_summary(state, br2, cs)["subtype"] == items["subtype"]["confirmed"]


def test_missing_item_is_unknown_not_patient_state():
    """확정값에 없는 칸은 patient_state 값으로 채우지 않는다 (알 수 없음)."""
    tests, cs = load("VC-0107")   # pT1c 18 mm, pN0
    assert judge("pathologic_size_mm", "gt", 20, tests, cs) is False
    assert judge("pathologic_size_mm", "gt", 20, tests, drop(cs, "stage.p_size_mm")) is None
    assert judge("pn_status", "eq", "negative", tests, drop(cs, "stage.pn")) is None
    assert inputs(cs)[1]["subtype"] == cs["items"]["subtype"]["confirmed"]   # 검사 권고 없이도 만든다
    assert inputs(cs)[1]["tests_needed"] == []
    with pytest.raises(TypeError):   # 예전처럼 biomarker_record를 넘기면 막는다
        inputs(cs, {"records": [], "tests_needed": []})


def test_subtype_and_markers_reach_prompt_and_gate():
    tests, cs = load("VC-0103")
    cs = change(change(change(cs, "subtype", "HR+/HER2+"), "HER2", "positive", marker=True), "gBRCA", "positive", marker=True)
    state, br2 = inputs(cs, tests)
    assert patient_summary(state, br2, cs)["subtype"] == "HR+/HER2+"
    records = {r["marker"]: r["status"] for r in br2["records"]}
    assert records["HER2"] == "positive" and records["gBRCA1"] == records["gBRCA2"] == "positive"
    assert pp._gate({"therapy": "Paclitaxel + trastuzumab", "drugs": ["Paclitaxel", "Trastuzumab"]},
                    records, br2["setting"]["disease"]) == ([], [])
    assert judge("her2", "eq", "positive", tests, cs) is True


def _genes(br2):
    return {r["marker"]: r["status"] for r in br2["records"] if r["marker"].startswith("gBRCA")}


def test_gbrca_unchanged_merge_does_not_split():
    """gBRCA 확정값이 확정값 detail의 유전자별 값을 합친 값과 같으면 유전자별 값을 쓴다 (gBRCA1만 양성인 환자의 gBRCA2를
    양성으로 바꾸지 않기). 의사가 합친 값을 바꾸면 두 유전자 모두 그 값이 된다. detail이 없으면 두 유전자 모두 확정값."""
    tests, cs = load("VC-0103")
    cs = change(cs, "gBRCA", "positive", marker=True)
    assert _genes(inputs(cs, tests)[1]) == {"gBRCA1": "positive", "gBRCA2": "positive"}   # detail 없음
    cs["items"]["markers"]["gBRCA"]["detail"] = {"gBRCA1": "positive", "gBRCA2": "negative"}
    assert _genes(inputs(cs, tests)[1]) == {"gBRCA1": "positive", "gBRCA2": "negative"}
    assert _genes(inputs(change(cs, "gBRCA", "negative", marker=True), tests)[1]) == \
        {"gBRCA1": "negative", "gBRCA2": "negative"}


def test_early_decision_prior_classes_empty():
    """조기 결정에서 이전 요법 칸을 저장하지 않으면 이전 치료 계열은 빈 목록 (None이면 질문지에 '알 수 없음'이 된다)."""
    tests, cs = load("VC-0124")   # 조기, 선행요법 결정
    assert inputs(drop(cs, "prior_regimens"), tests)[1]["setting"]["prior_drug_classes"] == []


def test_pathologic_items():
    """수술 후 환자: 병리 칸(pT·pN·병리 크기)을 바꾸면 병리 조건이 따르고, 임상 조건은 그대로."""
    tests, cs = load("VC-0107")
    cs2 = change(change(cs, "stage.p_size_mm", 25), "stage.pn", "positive")
    assert judge("pathologic_size_mm", "gt", 20, tests, cs2) is True
    assert judge("pn_status", "eq", "positive", tests, cs2) is True
    assert judge("clinical_size_mm", "gt", 20, tests, cs2) == judge("clinical_size_mm", "gt", 20, tests, cs)
    assert judge("pt_stage", "gte", "T2", tests, change(cs, "stage.pt", "T2")) is True


def test_clinical_items_for_neoadjuvant_case():
    tests, cs = load("VC-0124")   # 선행요법 결정, cT2 35 mm
    cs2 = change(change(cs, "stage.ct", "T3"), "stage.c_size_mm", 60)
    assert judge("ct_stage", "gte", "T3", tests, cs2) is True
    assert judge("clinical_size_mm", "gte", 50, tests, cs2) is True
    assert judge("cn_status", "eq", "positive", tests, change(cs, "stage.cn", "positive")) is True


def test_simple_condition_items():
    tests, cs = load("VC-0107")
    cs2 = change(change(change(cs, "stage.positive_ln_count", 4), "grade", 3), "age_at_index", 70)
    assert judge("positive_ln_count", "gte", 4, tests, cs2) is True
    assert judge("grade", "eq", 3, tests, cs2) is True
    assert judge("age_at_index", "gte", 65, tests, cs2) is True
    cs3 = change(change(cs, "cardiac_risk", "yes"), "stage.pn", "not_assessed")
    assert judge("cardiac_history", "eq", True, tests, cs3) is True
    assert judge("pn_status", "eq", "negative", tests, cs3) is None


def test_prior_regimens_change_history_prompt_and_conditions():
    """이전 요법을 바꾸면 투약 이력(질문지·급여 '이전 약'·주기·차수)과 이전 치료 계열이 그 목록을 따른다."""
    tests, cs = load("VC-0103")   # 보조 anastrozole 1줄
    regimen = {"drugs": ["paclitaxel"], "subclasses": ["taxane"], "setting": "neoadjuvant", "start_day": 10, "end_day": 94,
               "line_endocrine": None, "line_chemo": None, "response": "PR", "stop_reason": "completed",
               "progression_day": None, "cycles": {"value": 12, "interval_days": 7}, "ongoing": False}
    old = cs["items"]["prior_regimens"]["confirmed"]
    cs2 = change(cs, "prior_regimens", old + [regimen])
    state, br2 = inputs(cs2, tests)
    assert [t["drugs"] for t in patient_summary(state, br2, cs2)["treatment_history"]] == [["anastrozole"], ["paclitaxel"]]
    assert "Chemotherapy" in br2["setting"]["prior_drug_classes"]
    assert _neoadjuvant_drugs(state) == ["paclitaxel"]
    assert judge("prior_drugs", "contains", "taxane", tests, cs2) is True
    assert judge("prior_drugs", "contains", "taxane", tests, cs) is False
    assert judge("cycles_total", "gte", 12, tests, cs2, of={"drugs": ["paclitaxel"]}) is True


def test_early_decision_unsaved_rows_are_not_applicable():
    """조기 결정에서 화면 1이 해당 없다고 저장하지 않는 칸 (재발 유형·차수 간주·이전 요법)은 재발 없음·해당 없음·이력 없음."""
    tests, cs = load("VC-0124")   # 조기, 선행요법 결정
    cs = drop(drop(drop(cs, "recurrence_type"), "deemed_lines"), "prior_regimens")
    state = state_from_confirmed(cs)
    assert state["fields"]["recurrence"]["status"] == {"status": "present", "value": "none"}
    assert {d["status"] for d in state["fields"]["deemed_lines"]} == {"not_applicable"}
    assert state["fields"]["treatment_history"] == []
    assert judge("recurrence", "eq", "distant", tests, cs) is False


def test_menopause_sites_and_recurrence_type():
    tests, cs = load("VC-0103")
    cs2 = change(change(cs, "menopausal_status", "premenopausal"), "metastatic_sites", ["bone", "liver"])
    state, br2 = inputs(cs2, tests)
    summary = patient_summary(state, br2, cs2)
    assert summary["menopausal_status"] == "premenopausal" and summary["metastatic_sites"] == ["bone", "liver"]
    cs3 = change(cs, "recurrence_type", "locoregional_curative")
    assert judge("recurrence_operable", "eq", "yes", tests, cs3) is True
    assert judge("recurrence", "eq", "locoregional", tests, cs3) is True


def test_anthracycline_cumulative():
    tests, cs = load("VC-0101")
    cs2 = change(cs, "anthracycline_cumulative", {"doxorubicin": {"value": 480, "unit": "mg/m2"}})
    assert judge("cumulative_dose_mg_m2", "gte", 450, tests, cs2, of={"drugs": ["doxorubicin"]}) is True
    assert judge("cumulative_dose_mg_m2", "gte", 450, tests, cs2, of={"drugs": ["anthracycline"]}) is True
    cs3 = change(cs, "anthracycline_cumulative", {"doxorubicin": "not_recorded"})
    assert judge("cumulative_dose_mg_m2", "gte", 450, tests, cs3, of={"drugs": ["doxorubicin"]}) is None


def test_yp_items_for_post_neoadjuvant_rows():
    """선행 뒤 보조 행은 pT·pN·병리 크기 대신 ypTNM을 읽는다. 의사가 바꾼 yp 칸이 그 자리에 들어간다."""
    tests, cs = load("VC-0119")   # ypT2 ypN1a 잔존 25 mm
    assert judge("pathologic_size_mm", "gt", 20, tests, cs) is True
    cs2 = change(change(change(cs, "stage.yp_size_mm", 0), "stage.ypn", "negative"), "stage.ypt", "T1b")
    assert judge("pathologic_size_mm", "gt", 20, tests, cs2) is False
    assert judge("pn_status", "eq", "negative", tests, cs2) is True
    assert judge("pt_stage", "gte", "T2", tests, cs) is True
    assert judge("pt_stage", "gte", "T2", tests, cs2) is False
    assert judge("ct_stage", "gte", "T2", tests, cs2) == judge("ct_stage", "gte", "T2", tests, cs)   # 선행 전 cT는 그대로


def test_ypt0_compares_below_t1():
    """ypT0 (선행 뒤 원발 종양 없음)도 T 조건과 비교한다. 예전에는 T 순서에 T0가 없어 알 수 없음이었다 (2026-12-03)."""
    tests, cs = load("VC-0120")   # ypT0 ypN0
    assert judge("pt_stage", "gte", "T1c", tests, cs) is False
    assert judge("pt_stage", "lte", "T1", tests, cs) is True
    tests, cs = load("VC-0119")
    assert judge("pt_stage", "gte", "T2", tests, change(cs, "stage.ypt", "T0")) is False


def test_sex_age_histology_ecog():
    tests, cs = load("VC-0103")
    cs2 = change(change(change(change(cs, "sex", "male"), "age_at_diagnosis", 35), "histology", "ILC"), "ecog", 2)
    assert judge("sex", "eq", "MALE", tests, cs2) is True
    assert judge("sex", "eq", "MALE", tests, cs) is False
    assert judge("age", "lt", 40, tests, cs2) is True
    state, br2 = inputs(cs2, tests)
    assert patient_summary(state, br2, cs2)["histology"] == "ILC"
    assert state["fields"]["patient"]["ecog"]["value"] == 2
    assert state_from_confirmed(change(cs, "ecog", "not_recorded"))["fields"]["patient"]["ecog"] == {"status": "not_recorded"}


def test_conditions_checker_and_recommend_read_confirmed():
    """판정기와 recommend()는 확정값만 받는다 (화면 2·run_flow 순서)."""
    tests, cs = load("VC-0107")
    cs2 = change(cs, "stage.p_size_mm", 25)
    chunk = {"chunk_id": "row", "drugs": [], "reimbursement": {"conditions": {
        "all_of": [{"field": "pathologic_size_mm", "op": "gt", "value": 20, "text": "2cm 초과"}]}}}
    assert ce.make_conditions_checker(cs)({}, [chunk])["status"] == "not_met"
    assert ce.make_conditions_checker(cs2)({}, [chunk])["status"] == "met"

    prompts = []
    g = {"chunk_id": "g1", "doc_type": "guideline", "source": "ESMO-MBC", "version": "2026-05", "page_start": 1,
         "page_end": 1, "section_path": ["s"], "text": "t", "drugs": []}   # 청크가 없으면 LLM을 부르지 않으므로 하나
    recommend(change(cs, "subtype", "TNBC"), tests, [g], [], lambda text: prompts.append(text) or '{"options": []}', {}, "test")
    assert '"subtype": "TNBC"' in prompts[0]


def test_pdl1_changed_status_is_judged_by_status():
    """화면 1은 PD-L1 점수를 고칠 수 없어, 의사가 상태를 바꾸면 확정 상태로 판정한다 (D #211 검토 2026-12-08)."""
    tests, cs = load("VC-0104")   # 22C3 CPS 12, positive
    assert judge("pdl1_22c3_cps", "gte", 10, tests, cs) is True
    assert judge("pdl1_22c3_cps", "gte", 10, tests, change(cs, "PD-L1", "negative", marker=True)) is False
    assert judge("pdl1_22c3_cps", "gte", 10, tests, change(cs, "PD-L1", "not_done", marker=True)) is None
    tests, cs = load("VC-0115")   # 22C3 CPS 2, negative
    assert judge("pdl1_22c3_cps", "gte", 10, tests, cs) is False
    assert judge("pdl1_22c3_cps", "gte", 10, tests, change(cs, "PD-L1", "positive", marker=True)) is True


# ---------- 검사 권고도 확정값 기준 (B tests_needed_confirmed, 2026-12-09)
def chart_and_confirmed(case):
    base = CHARTS / case / "expected"
    return (json.loads((base / "patient_state.json").read_text(encoding="utf-8")),
            json.loads((base / "confirmed_state.json").read_text(encoding="utf-8")))


def confirmed_tests(ps, cs):
    return [t["rule_id"] for t in BM.tests_needed_confirmed(biomarker_view(cs), ps)]


@pytest.mark.parametrize("case", CASES)
def test_confirmed_tests_same_as_chart_when_unchanged(case):
    """화면 1에서 바꾸지 않은 정답 확정값이면 차트 기준(assess)과 검사 권고가 같다."""
    ps, cs = chart_and_confirmed(case)
    assert BM.tests_needed_confirmed(biomarker_view(cs), ps) == BM.assess(ps)["tests_needed"]


def test_confirmed_marker_value_removes_test():
    """차트엔 gBRCA 미시행이지만 의사가 결과를 넣으면 검사 권고에서 빠진다. 미시행으로 바꾸면 권고가 생긴다."""
    ps, cs = chart_and_confirmed("VC-0104")   # 전이성 TNBC, gBRCA1·2 미시행, PD-L1 CPS 12
    assert confirmed_tests(ps, cs) == ["BM4-GBRCA1", "BM4-GBRCA2"]
    assert confirmed_tests(ps, change(cs, "gBRCA", "negative", marker=True)) == []
    assert "BM4-PDL1" in confirmed_tests(ps, change(cs, "PD-L1", "not_done", marker=True))


def test_confirmed_subtype_drives_gene_tests():
    """아형을 HR+/HER2-로 확정하고 PIK3CA를 미시행으로 두면 PIK3CA 권고, 기록 없음이면 권고하지 않는다."""
    ps, cs = chart_and_confirmed("VC-0104")
    hr = change(change(cs, "subtype", "HR+/HER2-"), "PIK3CA", "not_done", marker=True)
    assert "BM4-PIK3CA" in confirmed_tests(ps, hr)
    assert "BM4-PIK3CA" not in confirmed_tests(ps, change(hr, "PIK3CA", "not_recorded", marker=True))


def test_chart_only_findings_stay():
    """HER2 IHC 2+·ISH 없음은 의사가 HER2 값을 골라도 ISH 권고가 남는다. '결과 대기' 원문은 미시행일 때만 '결과 확인'."""
    ps, cs = chart_and_confirmed("VC-0104")
    ps = copy.deepcopy(ps)
    ps["fields"]["receptors"]["her2_ihc"] = {"status": "present", "value": {"score": "2+"}, "raw": "HER2 2+"}
    assert "BM4-HER2-ISH" in confirmed_tests(ps, change(cs, "HER2", "low", marker=True))
    for gene in ("BRCA1", "BRCA2"):
        ps["fields"]["molecular"]["germline"][gene] = {"status": "not_done", "raw": "결과 대기"}
    assert confirmed_tests(ps, cs)[-2:] == ["BM4-GBRCA1-PENDING", "BM4-GBRCA2-PENDING"]
    assert not any(r.startswith("BM4-GBRCA") for r in confirmed_tests(ps, change(cs, "gBRCA", "negative", marker=True)))

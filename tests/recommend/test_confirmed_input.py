"""화면 1 의사 확정값을 B 입력으로 (src/recommend/confirmed_input.py, handoff_confirmed_state_to_B.md §6 6번 1단계).
의사가 바꾼 칸이 질문지·마커 관문·급여 조건 판정·후처리 입력에 들어가는지, 바꾸지 않으면 입력이 그대로인지 본다.
team_project 폴더에서 python -m pytest tests/recommend/test_confirmed_input.py
"""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from src.recommend import conditions_eval as ce
from src.recommend import postprocess as pp
from src.recommend.confirmed_input import apply_confirmed, edited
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
    base = CHARTS / case / "expected"
    ps = json.loads((base / "patient_state.json").read_text(encoding="utf-8"))
    cs = json.loads((base / "confirmed_state.json").read_text(encoding="utf-8"))
    return ps, BM.assess(ps), cs


def change(cs, key, value, marker=False):
    """의사가 화면 1에서 한 칸을 바꾼 확정값 (system은 그대로, status changed)."""
    out = copy.deepcopy(cs)
    items = out["items"]["markers"] if marker else out["items"]
    items.setdefault(key, {"system": None})
    items[key].update(confirmed=value, status="changed")
    return out


def judge(field, op, value, ps, br, cs, of=None):
    """급여 조건 항목 하나를 make_conditions_checker와 같은 순서(apply_confirmed → with_confirmed)로 판정."""
    ps2, br2 = apply_confirmed(ps, br, cs)
    item = {"field": field, "op": op, "value": value, "text": field, **({"of": of} if of else {})}
    return ce.evaluate_item(item, ce.with_confirmed(ps2, cs), br2)


@pytest.mark.parametrize("case", CASES)
def test_no_change_keeps_inputs(case):
    """화면 1에서 바꾼 칸이 없으면 입력을 그대로 돌려준다 (VC-0103은 차수 두 칸만 바뀌어 있고, 그 칸은 B가 이미 확정값으로 읽음)."""
    ps, br, cs = load(case)
    ps2, br2 = apply_confirmed(ps, br, cs)
    assert br2 == br
    assert {k: v for k, v in ps2.items() if k != "_confirmed_edits"} == ps
    assert not ps2.get("_confirmed_edits")


def test_subtype_and_markers_reach_prompt_and_gate():
    ps, br, cs = load("VC-0103")
    before = json.dumps(br, sort_keys=True)
    cs = change(change(change(cs, "subtype", "HR+/HER2+"), "HER2", "positive", marker=True), "gBRCA", "positive", marker=True)
    ps2, br2 = apply_confirmed(ps, br, cs)
    assert json.dumps(br, sort_keys=True) == before   # 받은 값은 그대로
    assert patient_summary(ps2, br2, cs)["subtype"] == "HR+/HER2+"
    records = {r["marker"]: r["status"] for r in br2["records"]}
    assert records["HER2"] == "positive" and records["gBRCA1"] == records["gBRCA2"] == "positive"
    assert pp._gate({"therapy": "Paclitaxel + trastuzumab", "drugs": ["Paclitaxel", "Trastuzumab"]},
                    records, br2["setting"]["disease"]) == ([], [])
    assert judge("her2", "eq", "positive", ps, br, cs) is True


def test_gbrca_unchanged_merge_does_not_split():
    """gBRCA 확정값이 두 유전자를 합친 값과 같으면 두 유전자를 바꾸지 않는다 (gBRCA1만 양성인 환자의 gBRCA2를 지키기)."""
    ps, br, cs = load("VC-0103")
    statuses = {r["marker"]: r["status"] for r in br["records"]}
    cs = change(cs, "gBRCA", "positive", marker=True)
    br = {**br, "records": [r for r in br["records"] if r["marker"] not in ("gBRCA1", "gBRCA2")]
          + [{"marker": "gBRCA1", "status": "positive"}, {"marker": "gBRCA2", "status": "negative"}]}
    _, br2 = apply_confirmed(ps, br, cs)
    assert {r["marker"]: r["status"] for r in br2["records"] if r["marker"].startswith("gBRCA")} == \
        {"gBRCA1": "positive", "gBRCA2": "negative"}
    assert statuses   # assess가 마커를 냈는지 (사례 확인)


def test_pathologic_size_and_n_follow_basis():
    """수술 후 환자(basis p): 크기·N을 바꾸면 병리 칸으로 판정, 임상 칸은 그대로."""
    ps, br, cs = load("VC-0107")   # pT1c 18 mm, pN0
    assert judge("pathologic_size_mm", "gt", 20, ps, br, cs) is False
    cs2 = change(change(cs, "stage.size_mm", 25), "stage.n", "positive")
    assert judge("pathologic_size_mm", "gt", 20, ps, br, cs2) is True
    assert judge("pn_status", "eq", "positive", ps, br, cs2) is True
    assert judge("clinical_size_mm", "gt", 20, ps, br, cs2) == judge("clinical_size_mm", "gt", 20, ps, br, cs)


def test_clinical_stage_for_neoadjuvant_case():
    ps, br, cs = load("VC-0124")   # 선행요법 결정, cT2 35 mm
    cs2 = change(change(cs, "stage.t", "T3"), "stage.size_mm", 60)
    assert judge("ct_stage", "gte", "T3", ps, br, cs2) is True
    assert judge("clinical_size_mm", "gte", 50, ps, br, cs2) is True


def test_simple_condition_items():
    ps, br, cs = load("VC-0107")
    cs2 = change(change(change(cs, "stage.positive_ln_count", 4), "grade", 3), "age_at_index", 70)
    assert judge("positive_ln_count", "gte", 4, ps, br, cs2) is True
    assert judge("grade", "eq", 3, ps, br, cs2) is True
    assert judge("age_at_index", "gte", 65, ps, br, cs2) is True
    cs3 = change(change(cs, "cardiac_risk", "yes"), "stage.n", "not_assessed")
    assert judge("cardiac_history", "eq", True, ps, br, cs3) is True
    assert judge("pn_status", "eq", "negative", ps, br, cs3) is None


def test_prior_regimens_change_history_prompt_and_conditions():
    """이전 요법을 바꾸면 투약 이력(질문지·급여 '이전 약'·주기·차수)과 이전 치료 계열이 그 목록을 따른다."""
    ps, br, cs = load("VC-0103")   # 보조 anastrozole 1줄
    regimen = {"drugs": ["paclitaxel"], "subclasses": ["taxane"], "setting": "neoadjuvant", "start_day": 10, "end_day": 94,
               "line_endocrine": None, "line_chemo": None, "response": "PR", "stop_reason": "completed",
               "progression_day": None, "cycles": {"value": 12, "interval_days": 7}, "ongoing": False}
    old = cs["items"]["prior_regimens"]["confirmed"]
    cs2 = change(cs, "prior_regimens", old + [regimen])
    ps2, br2 = apply_confirmed(ps, br, cs2)
    assert [t["drugs"] for t in patient_summary(ps2, br2, cs2)["treatment_history"]] == [["anastrozole"], ["paclitaxel"]]
    assert "Chemotherapy" in br2["setting"]["prior_drug_classes"]
    assert _neoadjuvant_drugs(ps2) == ["paclitaxel"]
    assert judge("prior_drugs", "contains", "taxane", ps, br, cs2) is True
    assert judge("prior_drugs", "contains", "taxane", ps, br, cs) is False
    assert judge("cycles_total", "gte", 12, ps, br, cs2, of={"drugs": ["paclitaxel"]}) is True


def test_menopause_sites_and_recurrence_type():
    ps, br, cs = load("VC-0103")
    cs2 = change(change(cs, "menopausal_status", "premenopausal"), "metastatic_sites", ["bone", "liver"])
    ps2, br2 = apply_confirmed(ps, br, cs2)
    summary = patient_summary(ps2, br2, cs2)
    assert summary["menopausal_status"] == "premenopausal" and summary["metastatic_sites"] == ["bone", "liver"]
    cs3 = change(cs, "recurrence_type", "locoregional_curative")
    assert judge("recurrence_operable", "eq", "yes", ps, br, cs3) is True
    assert judge("recurrence", "eq", "locoregional", ps, br, cs3) is True


def test_anthracycline_cumulative():
    ps, br, cs = load("VC-0101")
    cs2 = change(cs, "anthracycline_cumulative", {"doxorubicin": {"value": 480, "unit": "mg/m2"}})
    assert judge("cumulative_dose_mg_m2", "gte", 450, ps, br, cs2, of={"drugs": ["doxorubicin"]}) is True
    assert judge("cumulative_dose_mg_m2", "gte", 450, ps, br, cs2, of={"drugs": ["anthracycline"]}) is True
    cs3 = change(cs, "anthracycline_cumulative", {"doxorubicin": "not_recorded"})
    assert judge("cumulative_dose_mg_m2", "gte", 450, ps, br, cs3, of={"drugs": ["doxorubicin"]}) is None


def test_yp_items_for_post_neoadjuvant_rows():
    """2단계: 선행 뒤 보조 행은 pT·pN·병리 크기 대신 ypTNM을 읽는다. 의사가 바꾼 yp 칸이 그 자리에 들어간다."""
    ps, br, cs = load("VC-0119")   # ypT2 ypN1a 잔존 25 mm
    assert judge("pathologic_size_mm", "gt", 20, ps, br, cs) is True
    cs2 = change(change(change(cs, "stage.yp_size_mm", 0), "stage.yp_n", "negative"), "stage.yp_t", "T1b")
    assert judge("pathologic_size_mm", "gt", 20, ps, br, cs2) is False
    assert judge("pn_status", "eq", "negative", ps, br, cs2) is True
    assert judge("pt_stage", "gte", "T2", ps, br, cs) is True
    assert judge("pt_stage", "gte", "T2", ps, br, cs2) is False
    assert judge("ct_stage", "gte", "T2", ps, br, cs2) == judge("ct_stage", "gte", "T2", ps, br, cs)   # 선행 전 cT는 그대로


def test_ypt0_compares_below_t1():
    """ypT0 (선행 뒤 원발 종양 없음)도 T 조건과 비교한다. 예전에는 T 순서에 T0가 없어 알 수 없음이었다 (2026-12-03)."""
    ps, br, cs = load("VC-0120")   # ypT0 ypN0
    assert judge("pt_stage", "gte", "T1c", ps, br, cs) is False
    assert judge("pt_stage", "lte", "T1", ps, br, cs) is True
    ps, br, cs = load("VC-0119")
    assert judge("pt_stage", "gte", "T2", ps, br, change(cs, "stage.yp_t", "T0")) is False


def test_sex_age_histology_ecog():
    ps, br, cs = load("VC-0103")
    cs2 = change(change(change(change(cs, "sex", "male"), "age_at_diagnosis", 35), "histology", "ILC"), "ecog", 2)
    assert judge("sex", "eq", "MALE", ps, br, cs2) is True
    assert judge("sex", "eq", "MALE", ps, br, cs) is False
    assert judge("age", "lt", 40, ps, br, cs2) is True
    ps2, br2 = apply_confirmed(ps, br, cs2)
    assert patient_summary(ps2, br2, cs2)["histology"] == "ILC"
    assert ps2["fields"]["patient"]["ecog"]["value"] == 2
    ps3, _ = apply_confirmed(ps, br, change(cs, "ecog", "not_recorded"))
    assert ps3["fields"]["patient"]["ecog"] == {"status": "not_recorded"}


def test_conditions_checker_and_recommend_use_changes():
    """판정기와 recommend()가 confirmed_state를 받으면 바꾼 값을 쓴다 (화면 2·run_flow 순서)."""
    ps, br, cs = load("VC-0107")
    cs2 = change(cs, "stage.size_mm", 25)
    chunk = {"chunk_id": "row", "drugs": [], "reimbursement": {"conditions": {
        "all_of": [{"field": "pathologic_size_mm", "op": "gt", "value": 20, "text": "2cm 초과"}]}}}
    assert ce.make_conditions_checker(ps, br, confirmed_state=cs)({}, [chunk])["status"] == "not_met"
    assert ce.make_conditions_checker(ps, br, confirmed_state=cs2)({}, [chunk])["status"] == "met"

    prompts = []
    cs3 = change(cs, "subtype", "TNBC")
    recommend(ps, br, [], [], lambda text: prompts.append(text) or '{"options": []}', {}, "test", confirmed_state=cs3)
    assert '"subtype": "TNBC"' in prompts[0]
    assert edited(cs3) == {"subtype": "TNBC"}

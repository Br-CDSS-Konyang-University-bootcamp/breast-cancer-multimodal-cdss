"""화면 2 처방 선택 저장 (src/app/script/screen2.py save_decision)과 초안 스키마 src/app/prescription_decision.json.
LLM 없이 추천 결과 형식만 흉내 낸다. team_project 폴더에서 python -m pytest tests/app
"""
import json

import pytest
from jsonschema import Draft202012Validator

from src.app.script import screen2 as s2

CONFIRMED = json.loads((s2.ROOT / "tests" / "fixtures" / "virtual_charts" / "VC-0103" / "expected" / "confirmed_state.json")
                       .read_text(encoding="utf-8"))
OPTIONS = [{"therapy": "ET alone", "drugs": [], "evidence": "LoE V, GoR B", "reimbursement": "no_criteria"},
           {"therapy": "Fulvestrant—ribociclib", "drugs": ["fulvestrant", "ribociclib"], "evidence": "LoE I, GoR A",
            "reimbursement": "covered_conditions_unverified", "reimbursement_reason": "조건 충족 (r09)",
            "citations": ["esmo-mbc-2026-05-luminal-1l-0fd38a"],
            "reimbursement_citations": ["hira-booklet-20261101-bc-pal-endo-2lplus-r09"]}]
REC = {"recommendation": {"generated_at": "2026-11-03T09:13:00+09:00", "model": "qwen3:14b", "options": OPTIONS},
       "ranked": s2.ranked(OPTIONS)}


def save(tmp_path, **body):
    return s2.save_decision({"decided_by": "user-test", **body}, CONFIRMED, REC, tmp_path)


def test_accept_option_records_shown_rank(tmp_path):
    """options[1]은 근거 수준(I, A)이 높아 화면에서 1안으로 보인다. selected_rank가 1, 급여 분류와 근거 인용을 옮긴다."""
    path, doc, errors = save(tmp_path, action="accept_option", selected_option_index=1)
    assert errors == [] and path.name == "v1.json"
    assert (doc["selected_option_index"], doc["selected_rank"]) == (1, 1)
    assert doc["reimbursement"] == "covered_conditions_unverified"
    assert doc["reimbursement_reason"] == "조건 충족 (r09)"
    assert doc["citations"] == ["esmo-mbc-2026-05-luminal-1l-0fd38a"]
    assert doc["reimbursement_citations"] == ["hira-booklet-20261101-bc-pal-endo-2lplus-r09"]
    assert doc["setting"] == "palliative" and doc["line"] is None
    assert json.loads(path.read_text(encoding="utf-8")) == doc


def test_custom_and_defer(tmp_path):
    _, doc, errors = save(tmp_path, action="custom", drugs=["capecitabine"], setting="palliative", line="2L")
    assert errors == [] and doc["therapy"] == "capecitabine" and doc["reimbursement"] is None
    assert (doc["citations"], doc["reimbursement_citations"], doc["reimbursement_reason"]) == ([], [], None)
    path, doc, errors = save(tmp_path, action="defer", defer_reason="mdt")
    assert errors == [] and path.name == "v2.json" and doc["therapy"] is None


@pytest.mark.parametrize("body, msg", [
    ({"action": "defer", "defer_reason": "다학제 회의"}, "보류 이유"),   # 코드가 아닌 한국어 문장
    ({"action": "accept_option", "selected_option_index": 5}, "추천안"),
    ({"action": "custom", "drugs": [], "setting": "palliative"}, "약을 하나 이상"),
    ({"action": "custom", "drugs": ["capecitabine"], "setting": "maintenance"}, "setting"),   # 스키마가 막음
])
def test_refuses(tmp_path, body, msg):
    path, _, errors = save(tmp_path, **body)
    assert path is None and any(msg in e for e in errors)
    assert not any(tmp_path.iterdir())


def test_schema_action_rules(tmp_path):
    """action마다 비워야 할 칸: 보류인데 처방이 있으면 실패."""
    schema = json.loads(s2.DECISION_SCHEMA.read_text(encoding="utf-8"))
    _, doc, _ = save(tmp_path, action="defer", defer_reason="other")
    v = Draft202012Validator(schema)
    assert list(v.iter_errors(doc)) == []
    assert list(v.iter_errors({**doc, "therapy": "capecitabine"}))


# 현재 치료 유지와 보조 약물 (팀 안건 A src/input/team_agenda_A_2026-11-04.md, VC-0108)
VC0108 = json.loads((s2.ROOT / "tests" / "fixtures" / "virtual_charts" / "VC-0108" / "expected" / "confirmed_state.json")
                    .read_text(encoding="utf-8"))
SUPPORTIVE = [{"therapy": "denosumab", "drugs": ["denosumab"], "reimbursement": "covered",
               "reimbursement_reason": "조건 충족 (supp-denosumab-1)", "citations": ["esmo-mbc-2026-05-site-bone-087674"],
               "reimbursement_citations": ["hira-booklet-20261101-supp-denosumab-1"]},
              {"therapy": "zoledronic acid", "drugs": ["zoledronic acid"], "reimbursement": "covered_conditions_unverified",
               "reimbursement_reason": "확인 필요", "citations": ["esmo-mbc-2026-05-site-bone-087674"],
               "reimbursement_citations": ["hira-booklet-20261101-supp-zoledronic-b"]}]
REC_SUPP = {"recommendation": {**REC["recommendation"], "supportive_options": SUPPORTIVE}, "ranked": REC["ranked"]}


def test_continue_current_with_supportive(tmp_path):
    """VC-0108: 투약 중인 ribociclib + letrozole 유지 + denosumab 시작을 한 번에 저장한다."""
    path, doc, errors = s2.save_decision({"decided_by": "user-test", "action": "continue_current",
                                          "supportive_option_indexes": [0, 0]}, VC0108, REC_SUPP, tmp_path)
    assert errors == [] and path.name == "v1.json"
    assert (doc["therapy"], doc["drugs"]) == ("ribociclib + letrozole", ["ribociclib", "letrozole"])
    assert (doc["setting"], doc["line"], doc["reimbursement"], doc["citations"]) == ("palliative", None, None, [])
    assert doc["selected_option_index"] is None and doc["selected_rank"] is None
    assert [s["therapy"] for s in doc["supportive"]] == ["denosumab"]   # 같은 번호를 두 번 보내도 한 번
    assert doc["supportive"][0]["reimbursement_citations"] == ["hira-booklet-20261101-supp-denosumab-1"]


def test_supportive_with_accept_and_defer(tmp_path):
    """보조 약물은 추천안 채택·보류와도 함께 고를 수 있다."""
    _, doc, errors = s2.save_decision({"decided_by": "user-test", "action": "accept_option", "selected_option_index": 1,
                                       "supportive_option_indexes": [1]}, CONFIRMED, REC_SUPP, tmp_path)
    assert errors == [] and doc["therapy"] == "Fulvestrant—ribociclib"
    assert doc["supportive"][0]["option_index"] == 1 and doc["supportive"][0]["reimbursement"] == "covered_conditions_unverified"
    _, doc, errors = s2.save_decision({"decided_by": "user-test", "action": "defer", "defer_reason": "pending_test",
                                       "supportive_option_indexes": [0]}, CONFIRMED, REC_SUPP, tmp_path)
    assert errors == [] and doc["therapy"] is None and len(doc["supportive"]) == 1


@pytest.mark.parametrize("confirmed, body, msg", [
    (CONFIRMED, {"action": "continue_current"}, "투약 중인 치료가 없어"),   # VC-0103: anastrozole 진행 뒤 투약 중인 약 없음
    (VC0108, {"action": "continue_current", "supportive_option_indexes": [2]}, "보조 약물"),
    (VC0108, {"action": "continue_current", "supportive_option_indexes": ["0"]}, "보조 약물"),
])
def test_refuses_continue_and_supportive(tmp_path, confirmed, body, msg):
    path, _, errors = s2.save_decision({"decided_by": "user-test", **body}, confirmed, REC_SUPP, tmp_path)
    assert path is None and any(msg in e for e in errors)


def test_schema_continue_current_rules(tmp_path):
    """현재 치료 유지는 급여·근거 인용을 옮기지 않는다 (다시 판정하지 않음)."""
    v = Draft202012Validator(json.loads(s2.DECISION_SCHEMA.read_text(encoding="utf-8")))
    _, doc, _ = s2.save_decision({"decided_by": "user-test", "action": "continue_current"}, VC0108, REC_SUPP, tmp_path)
    assert list(v.iter_errors(doc)) == []
    assert list(v.iter_errors({**doc, "reimbursement": "covered"}))
    assert list(v.iter_errors({**doc, "drugs": []}))


CAND_OPTIONS = [{"therapy": "AI—palbociclib", "drugs": [], "evidence": "LoE I, GoR A", "reimbursement": "covered_conditions_unverified",
                 "reimbursement_basis": "drug_undetermined", "reimbursement_reason": "약 조합 2개로 펼쳐 판정",
                 "citations": ["esmo-mbc-2026-05-luminal-1l-0fd38a"], "reimbursement_citations": ["r-let-pal"],
                 "candidates": [
                     {"drugs": ["letrozole", "palbociclib"], "reimbursement": "covered_conditions_unverified",
                      "reimbursement_basis": "conditions_unverified", "reimbursement_reason": "r-let-pal 확인 필요",
                      "reimbursement_citations": ["r-let-pal"], "copay": None},
                     {"drugs": ["exemestane", "palbociclib"], "reimbursement": "no_criteria",
                      "reimbursement_basis": "no_matching_row", "reimbursement_reason": "맞는 급여 행 없음",
                      "reimbursement_citations": [], "copay": None}]}]
CAND_REC = {"recommendation": {"generated_at": "2026-11-17T09:00:00+09:00", "model": "qwen3:14b", "options": CAND_OPTIONS},
            "ranked": s2.ranked(CAND_OPTIONS)}


def test_accept_class_option_needs_candidate(tmp_path):
    """계열 이름 안은 약 조합(candidates)을 하나 골라야 저장된다. 고른 조합의 약·급여·근거를 옮긴다 (2026-11-17)."""
    path, _, errors = s2.save_decision({"decided_by": "u", "action": "accept_option", "selected_option_index": 0},
                                       CONFIRMED, CAND_REC, tmp_path)
    assert path is None and any("약 조합" in e for e in errors)
    path, doc, errors = s2.save_decision({"decided_by": "u", "action": "accept_option", "selected_option_index": 0,
                                          "selected_candidate_index": 1}, CONFIRMED, CAND_REC, tmp_path)
    assert errors == [] and doc["selected_candidate_index"] == 1
    assert doc["drugs"] == ["exemestane", "palbociclib"] and doc["therapy"] == "AI—palbociclib: exemestane + palbociclib"
    assert (doc["reimbursement"], doc["reimbursement_basis"], doc["reimbursement_citations"]) == ("no_criteria", "no_matching_row", [])


def test_basis_copied_and_null_outside_accept(tmp_path):
    _, doc, errors = save(tmp_path, action="accept_option", selected_option_index=1)
    assert errors == [] and doc["selected_candidate_index"] is None and doc["reimbursement_basis"] is None   # 옛 추천 결과는 칸이 없음
    _, doc, errors = save(tmp_path, action="defer", defer_reason="mdt")
    assert errors == [] and doc["reimbursement_basis"] is None and doc["selected_candidate_index"] is None


def test_ranked_same_evidence_uses_reimbursement_tier_then_llm_order():
    """근거 수준이 같으면 급여·조건 확인 필요를 한 등급으로 보고 LLM 순서를 따르고, 급여 기준 없음은 뒤로 (2026-11-30, VC-0104)."""
    opts = [{"evidence": "LoE I, GoR A", "reimbursement": "no_criteria"},
            {"evidence": "LoE I, GoR A", "reimbursement": "covered_conditions_unverified"},
            {"evidence": "LoE I, GoR A", "reimbursement": "covered"},
            {"evidence": "LoE II, GoR B", "reimbursement": "covered"}]
    assert [o["index"] for o in s2.ranked(opts)] == [1, 2, 0, 3]


def test_ranked_ties_follow_retrieval_order_not_llm_order():
    """근거·급여가 같으면 인용한 지침 청크의 C 검색 순위가 앞인 후보가 먼저 (2026-12-09 VC-0116: LLM 순서에 따라 1순위가
    Anthracycline(검색 3위 청크) ↔ Carboplatin(검색 1위 청크)으로 바뀌었다). 검색 순위도 같으면 LLM 순서."""
    opts = [{"therapy": "Anthracycline", "evidence": "LoE I, GoR A", "reimbursement": "covered", "citations": ["g3"]},
            {"therapy": "Capecitabine", "evidence": "LoE I, GoR A", "reimbursement": "covered", "citations": ["g1"]},
            {"therapy": "Carboplatin", "evidence": "LoE I, GoR A", "reimbursement": "covered", "citations": ["g2", "g1"]},
            {"therapy": "Olaparib", "evidence": "LoE I, GoR A", "reimbursement": "no_criteria", "citations": ["g1"]}]
    assert [o["therapy"] for o in s2.ranked(opts, ["g1", "g2", "g3"])] == ["Capecitabine", "Carboplatin", "Anthracycline",
                                                                          "Olaparib"]
    assert [o["index"] for o in s2.ranked(opts)] == [0, 1, 2, 3]   # 검색 순위를 모르면 예전처럼 LLM 순서


def test_ranked_her2_early_puts_anti_her2_first():
    """HER2 양성 조기면 HER2 표적치료가 든 후보가 근거·급여보다 먼저 (2026-12-11 VH-T0438·T0491: 근거가 같은 I, A라 급여인 AI가
    급여 기준 없는 항HER2 요법을 앞질러 1순위가 AI만 되었다). 약 목록이 없으면 요법 글(anti-HER2, HER2-directed)로 본다."""
    opts = [{"therapy": "anastrozole", "drugs": ["anastrozole"], "evidence": "LoE I, GoR A", "reimbursement": "covered"},
            {"therapy": "HER2-directed therapy for 12 months", "evidence": "LoE I, GoR A", "reimbursement": "no_criteria"},
            {"therapy": "TH", "drugs": ["paclitaxel", "trastuzumab"], "evidence": "LoE III, GoR B", "reimbursement": "no_criteria"}]
    assert [o["index"] for o in s2.ranked(opts, her2_first=True)] == [1, 2, 0]
    assert [o["index"] for o in s2.ranked(opts)] == [0, 1, 2]   # HER2 음성·전이는 예전 순서
    early = {"items": {"subtype": {"confirmed": "HR+/HER2+"}, "setting.disease": {"confirmed": "early"}}}
    assert s2.her2_early(early)
    assert not s2.her2_early({"items": {**early["items"], "setting.disease": {"confirmed": "metastatic"}}})
    assert not s2.her2_early({"items": {**early["items"], "subtype": {"confirmed": "HR+/HER2-"}}})


def test_drug_types_for_custom_search():
    """기타 처방 약 고르기의 종류 · 세부 (2026-12-11). 요법 조합 이름은 성분 약의 종류 · 세부를 모두 붙인다."""
    t = s2.drug_types(["letrozole", "docetaxel+cyclophosphamide", "pertuzumab+trastuzumab", "없는 약"])
    assert t["letrozole"] == {"classes": ["내분비요법"], "pairs": [["내분비요법", "AI_nonsteroidal"]]}
    assert t["docetaxel+cyclophosphamide"] == {"classes": ["항암화학요법"], "pairs": [["항암화학요법", "taxane"], ["항암화학요법", ""]]}
    assert t["pertuzumab+trastuzumab"]["classes"] == ["HER2 표적치료"]
    assert t["없는 약"] == {"classes": [], "pairs": []}
    # 조합의 세부는 그 성분의 종류와 짝: tamoxifen(내분비요법, SERM) + doxorubicin(항암화학요법, 안트라사이클린)
    combo = s2.drug_types(["doxorubicin+cyclophosphamide+tamoxifen"])["doxorubicin+cyclophosphamide+tamoxifen"]
    assert ["내분비요법", "SERM"] in combo["pairs"] and ["항암화학요법", "anthracycline"] in combo["pairs"]
    assert ["내분비요법", "anthracycline"] not in combo["pairs"]
    names = s2.drug_list()
    assert all(s2.drug_types(names)[n]["classes"] for n in names)   # 사전의 약은 모두 종류가 있다

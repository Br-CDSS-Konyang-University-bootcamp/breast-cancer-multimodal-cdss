# tests/rag/test_retrieve.py
# retrieve_for_recommend: patient_state + biomarker_record → B의 recommend()에 넘길 (지침 청크, 급여 청크)
import json
import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("qdrant_client")

from qdrant_client import QdrantClient  # noqa: E402

BASE_DIR = Path(__file__).resolve().parents[2]
# 옛 방식(patient_state + biomarker_record) 입력. TCGA 예시가 삭제돼(2026-10-27, A) 가상 차트 VC-0101로 바꿨다:
# 보조 AC-T·AI 뒤 뼈·간 전이, 1차 CDK4/6 + AI 진행, ESR1 변이로 내분비 2차 결정
PATIENT = json.loads((BASE_DIR / "tests" / "fixtures" / "virtual_charts" / "VC-0101" / "expected" /
                      "patient_state.json").read_text(encoding="utf-8"))
RECORD = {
    "subtype": "HR+/HER2-",
    "setting": {"disease": "metastatic", "line": "2L"},
    "records": [{"marker": "ESR1", "status": "positive", "rag_tags": ["ESR1-mut"]},
                {"marker": "gBRCA1", "status": "negative", "rag_tags": ["gBRCA"]},
                {"marker": "gBRCA2", "status": "negative", "rag_tags": ["gBRCA"]}],
}


class FakeModel:
    def encode(self, texts, show_progress_bar=False):
        import numpy as np
        return np.ones((len(texts), 1024)) if isinstance(texts, list) else np.ones(1024)


def _reimb(cid, drugs, line):
    return {"chunk_id": cid, "doc_type": "reimbursement", "chunk_kind": "reimbursement_condition", "text": cid,
            "drugs": drugs, "setting": ["locally_advanced", "metastatic"], "line": line, "subtype": ["any"],
            "parent_id": None, "superseded_by": None, "source": "HIRA-booklet", "version": "2026-10-01",
            "reimbursement": {"source_type": "baseline", "notice_no": "제2026-1호", "effective_from": "2024-01-01"}}


@pytest.fixture
def index(monkeypatch):
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        monkeypatch.setitem(sys.modules, "sentence_transformers",
                            types.SimpleNamespace(SentenceTransformer=None, CrossEncoder=None))
    from src.rag import client as rag_client
    from src.rag import indexer, searcher
    from src.rag.chunk_store import load_guideline_chunks, select_index_chunks

    monkeypatch.setattr(rag_client, "_client", QdrantClient(":memory:"))
    monkeypatch.setattr(rag_client, "_model", FakeModel())
    searcher.clear_search_cache()
    indexer.init_collection()
    indexer.index_chunks(select_index_chunks(load_guideline_chunks()))
    indexer.index_chunks([_reimb("r-fulv", ["fulvestrant"], ["2L", ">=3L"]),
                          _reimb("r-fulv-1l", ["fulvestrant"], ["1L"]),
                          _reimb("r-zol", ["zoledronic acid"], ["any"])])
    yield
    rag_client._client = None


def test_patient_from_state_reads_schema_fields():
    from src.rag.retrieve import patient_from_state
    p = patient_from_state(PATIENT, "metastatic")
    assert p["metastatic_sites"] == ["bone", "liver"] and p["menopausal_status"] == "postmenopausal"
    assert p["stage_at_diagnosis"] == "early" and p["pcr"] is None
    assert {"AI_nonsteroidal", "CDK4/6_inhibitor"} <= set(p["prior_subclasses"])  # 보조 AI와 전이 후 CDK4/6
    assert "Bone-modifying Agent" not in p["prior_classes"]  # 골 보호제는 이전 치료로 넣지 않는다
    assert patient_from_state(PATIENT, "early")["prior_subclasses"] == []  # 전이성일 때만


def test_retrieve_returns_guideline_with_parents_and_matching_reimbursement(index, monkeypatch):
    from src.rag import searcher
    from src.rag.retrieve import retrieve_for_recommend
    calls, real = [], searcher.search_guidelines
    monkeypatch.setattr(searcher, "search_guidelines", lambda **kw: calls.append(kw) or real(**kw))
    from src.rag.retrieve import OldInputWarning
    with pytest.warns(OldInputWarning, match="confirmed_state"):  # 옛 방식은 재발 시점 값이 빠져 틀릴 수 있다고 알린다
        guideline, reimbursement = retrieve_for_recommend(PATIENT, RECORD, as_of="2026-10-20", rerank=False)
    # 주 검색 1번 + 뼈 전이 추가 검색 1번 (간은 부위별 질의 없음, de novo 아님: 진단 시 조기) + 알고리즘 그림 경로 검색 1번 (주 검색과 같은 조건).
    # 모두 부모를 붙여 달라고 부른다
    assert [kw["query_text"].split()[0] for kw in calls] == ["second-line", "bone", "second-line"]
    assert [kw.get("chunk_kind", "recommendation") for kw in calls] == ["recommendation", "recommendation", "algorithm"]
    assert all(kw["with_parent"] and kw["negative_tags"] == ["gBRCA"] for kw in calls)
    assert guideline and all(c["doc_type"] == "guideline" and c["parent"] for c in guideline)
    assert len({c["chunk_id"] for c in guideline}) == len(guideline)
    kinds = [c["chunk_kind"] for c in guideline]
    assert "algorithm" in kinds and kinds == sorted(kinds, key=lambda k: k == "algorithm")  # 알고리즘 경로는 맨 뒤
    drugs = {d for c in guideline if c["chunk_kind"] != "algorithm" for d in c["drugs"]}
    assert all(r["doc_type"] == "reimbursement" and set(r["matched_drugs"]) <= drugs for r in reimbursement)
    ids = {r["chunk_id"] for r in reimbursement}
    if "fulvestrant" in drugs:
        assert "r-fulv" in ids and "r-fulv-1l" not in ids  # 2차 환자에게 1차 급여 행은 거른다
    if "zoledronic acid" in drugs:
        assert "r-zol" in ids


VC0103 = json.loads((BASE_DIR / "tests" / "fixtures" / "virtual_charts" / "VC-0103" / "expected" /
                     "confirmed_state.json").read_text(encoding="utf-8"))


def test_from_confirmed_state_reads_only_confirmed_values():
    # VC-0103: 보조 anastrozole 복용 중 폐 전이, 폐경 후, PIK3CA·ESR1 음성, 고식적 내분비 1차 결정
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    record, patient, lines = from_confirmed_state(VC0103)
    assert (record["subtype"], record["setting"]["disease"], record["setting"]["line"]) == ("HR+/HER2-", "metastatic", "1L")
    assert patient["metastatic_sites"] == ["lung"] and patient["menopausal_status"] == "postmenopausal"
    assert patient["prior_subclasses"] == ["AI_nonsteroidal"] and patient["endocrine_relapse_12m"] == "yes"
    assert patient["stage_at_diagnosis"] is None  # 재발 전이라 de novo가 아니다
    args = search_args(record, **patient)
    assert "recurring while receiving adjuvant ET" in args["query_text"]  # ESMO 1차 갈림길 (fulvestrant-CDK4/6 쪽)
    assert args["endocrine_relapse_12m"] == "yes"  # 반대 갈래(AI-CDK4/6) 권고 감점에 쓴다
    assert {"PIK3CA-mut", "ESR1-mut"} <= set(args["negative_tags"]) and args["biomarker_tags"] == []
    # 보조 내분비 중 재발(DEEM-ENDO-ADJ-1Y met)이면 급여는 '2차 이상' 내분비 행까지 찾는다 (공고 3.다.7·9)
    assert lines == {"guideline": ["1L"], "reimbursement": ["1L", "2L"], "classes": ["Hormone Therapy"]}


def test_high_risk_early_goes_into_query_for_early_only():
    # 조기 고위험(ESMO 기준)이면 질의에 "high-risk"를 넣는다 (ESMO EBC 연장 내분비·abemaciclib 권고, 평가 E05)
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state

    def state(disease, risk):
        items = {"setting.disease": {"confirmed": disease}, "subtype": {"confirmed": "HR+/HER2-"},
                 "setting.phase": {"confirmed": "adjuvant"}, "menopausal_status": {"confirmed": "postmenopausal"},
                 "high_risk_early": {"confirmed": risk}}
        if disease == "metastatic":
            items["setting.line_endocrine"] = {"confirmed": "1L"}
        return {"items": items, "decision_context": {}}
    record, patient, _ = from_confirmed_state(state("early", {"hira": "unknown", "esmo": "yes"}))
    assert patient["high_risk_early"] == "yes" and "high-risk" in search_args(record, **patient)["query_text"]
    # ESMO 기준이 unknown이어도 심평원 기준이 yes면 ESMO 기준도 만족한다
    assert from_confirmed_state(state("early", {"hira": "yes", "esmo": "unknown"}))[1]["high_risk_early"] == "yes"
    record, patient, _ = from_confirmed_state(state("early", {"hira": "no", "esmo": "no"}))
    assert "high-risk" not in search_args(record, **patient)["query_text"]
    record, patient, _ = from_confirmed_state(state("metastatic", {"hira": "yes", "esmo": "yes"}))
    assert patient["high_risk_early"] is None and "high-risk" not in search_args(record, **patient)["query_text"]


def test_visceral_crisis_goes_into_metastatic_query():
    # 장기 위기면 ESMO 표현 "imminent organ failure"를 질의에 넣는다 (M06·M50, 2026-10-22 confirmed_state 추가 항목)
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    items = json.loads(json.dumps(VC0103["items"]))
    items["visceral_crisis"] = {"confirmed": "yes"}
    record, patient, _ = from_confirmed_state({**VC0103, "items": items})
    assert patient["visceral_crisis"] == "yes" and "imminent organ failure" in search_args(record, **patient)["query_text"]
    items["visceral_crisis"] = {"confirmed": "no"}
    record, patient, _ = from_confirmed_state({**VC0103, "items": items})
    assert "imminent organ failure" not in search_args(record, **patient)["query_text"]
    assert from_confirmed_state(VC0103)[1]["visceral_crisis"] is None  # 항목이 없으면 넣지 않는다


def test_contraindicated_classes_go_into_metastatic_query():
    # 쓰지 못하는 약 계열이 있으면 "comorbidities"를 질의에 넣어 내분비 단독 권고(ESMO M05·M35)를 찾는다 (2026-10-29)
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    items = json.loads(json.dumps(VC0103["items"]))
    items["contraindicated_classes"] = {"confirmed": ["CDK4/6_inhibitor"]}
    record, patient, _ = from_confirmed_state({**VC0103, "items": items})
    assert patient["contraindicated"] == "present" and "comorbidities" in search_args(record, **patient)["query_text"]
    items["contraindicated_classes"] = {"confirmed": []}
    record, patient, _ = from_confirmed_state({**VC0103, "items": items})
    assert patient["contraindicated"] is None and "comorbidities" not in search_args(record, **patient)["query_text"]


def test_decision_lines_by_subtype_and_setting():
    from src.rag.retrieve import decision_lines

    def item(value):
        return {"confirmed": value}
    hr = {"setting.disease": item("metastatic"), "subtype": item("HR+/HER2-"),
          "setting.line_endocrine": item(">=3L"), "setting.line_chemo": item("1L"), "deemed_lines": item({})}
    assert decision_lines(hr) == {"guideline": [">=3L", "1L"], "reimbursement": [">=3L", "1L"],
                                  "classes": ["Hormone Therapy"]}
    no_more_et = {**hr, "setting.line_endocrine": item("not_applicable")}
    assert decision_lines(no_more_et)["guideline"] == ["1L"]
    her2 = {**hr, "subtype": item("HR-/HER2+"), "setting.line_chemo": item("2L"),
            "deemed_lines": item({"DEEM-HER2ADC-6M": "met"})}
    assert decision_lines(her2)["reimbursement"] == [">=3L", "2L"]
    assert decision_lines(her2)["classes"] == ["Chemotherapy", "HER2-targeted Therapy"]
    # HR+/HER2+는 ESMO HER2 양성 장(항HER2 순서)이라 항암 차수가 주 검색, 급여는 내분비 차수 행도 찾는다
    hr_her2 = {**hr, "subtype": item("HR+/HER2+")}
    assert decision_lines(hr_her2) == {"guideline": ["1L"], "reimbursement": [">=3L", "1L"],
                                       "classes": ["Chemotherapy", "HER2-targeted Therapy"]}
    early = {"setting.disease": item("early"), "subtype": item("TNBC"), "setting.phase": item("neoadjuvant")}
    assert decision_lines(early)["guideline"] == ["neoadjuvant"] and decision_lines(early)["reimbursement"] == ["neoadjuvant"]


def test_retrieve_with_confirmed_state(index, monkeypatch):
    # 가짜 임베딩은 순위가 임의라, 지침 검색은 VC-0103의 정답 권고(fulvestrant-CDK4/6)를 돌려주게 고정하고
    # 급여 검색은 실제 함수로 가짜 급여 행(1L, 2L·>=3L)을 찾는다
    from src.rag import reimbursement_search, searcher
    from src.rag.chunk_store import get_chunk, get_parent
    from src.rag.retrieve import retrieve_for_recommend
    answer = get_chunk("esmo-mbc-2026-05-luminal-1l-0fd38a")
    searches, calls, real = [], [], reimbursement_search.search_reimbursement
    monkeypatch.setattr(searcher, "search_guidelines",
                        lambda **kw: searches.append(kw) or [{**answer, "score": 1.0, "parent": get_parent(answer)}])
    monkeypatch.setattr(reimbursement_search, "search_reimbursement",
                        lambda drugs, **kw: calls.append((drugs, kw)) or real(drugs, **kw))
    guideline, reimbursement = retrieve_for_recommend(VC0103, rerank=False)
    assert [c["chunk_id"] for c in guideline] == [answer["chunk_id"]] and guideline[0]["parent"]
    assert "recurring while receiving adjuvant ET" in searches[0]["query_text"]
    # 기준일은 확정 시각의 날짜, 급여 차수는 1L과 간주 규칙(DEEM-ENDO-ADJ-1Y)의 2L
    assert {kw["as_of"] for _, kw in calls} == {"2026-10-21"} and {kw["line"] for _, kw in calls} == {"1L", "2L"}
    assert {"r-fulv", "r-fulv-1l"} <= {r["chunk_id"] for r in reimbursement}  # '2차 이상' 행도 빠지지 않는다
    # 급여만 있는 행: 같은 병기·차수·아형인데 권고의 약으로 찾지 못한 행 (zoledronic acid, any). 이미 찾은 행은 빠진다
    guideline, reimbursement, only = retrieve_for_recommend(VC0103, rerank=False, with_reimbursement_only=True)
    assert [r["chunk_id"] for r in only] == ["r-zol"]
    assert not {r["chunk_id"] for r in only} & {r["chunk_id"] for r in reimbursement}
    with pytest.raises(TypeError):
        retrieve_for_recommend({"subtype": "HR+/HER2-"})  # biomarker_record 없이 confirmed_state도 아니면 거부


def test_public_api():
    import src.rag as rag
    assert callable(rag.retrieve_for_recommend)


def test_check_case_validates_and_summarizes_without_text():
    from src.rag.check_case import summarize, validate
    assert validate(VC0103) == []  # A의 예시는 schemas/confirmed_state.json을 통과한다
    row = {"chunk_id": "r-1", "text": "공고 원문", "matched_drugs": ["fulvestrant"], "extra_drugs": ["palbociclib"],
           "setting": ["metastatic"], "line": ["2L"], "parents": [{"chunk_id": "r-l2"}],
           "reimbursement": {"notice_no": "제2026-1호"}}
    out = summarize([], [row], [row])
    assert out["reimbursement"][0]["parents"] == ["r-l2"] and "text" not in out["reimbursement"][0]
    assert out["reimbursement_only"][0]["chunk_id"] == "r-1"


def test_visceral_crisis_goes_to_search_args():
    # 의사가 확정한 장기 위기(yes)는 검색 감점 인자로 넘어간다 (searcher._crisis_adjust). VC-0126
    import json
    from pathlib import Path
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    path = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts/VC-0126/expected/confirmed_state.json"
    record, patient, _ = from_confirmed_state(json.loads(path.read_text(encoding="utf-8")))
    assert search_args(record, **patient)["visceral_crisis"] == "yes"
    assert "visceral_crisis" not in search_args(record, **{**patient, "visceral_crisis": "no"})


def test_prior_metastatic_chemo_from_chemo_line():
    # 고식 항암 차수 1L → 전이 후 항암 없음, 2L 이상 → 있음. 보조 항암(VC-0113의 AC·paclitaxel)은 세지 않는다
    import json
    from pathlib import Path
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"
    got = {}
    for case in ("VC-0113", "VC-0114", "VC-0105"):
        record, patient, _ = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        got[case] = search_args(record, **patient).get("prior_metastatic_chemo")
    assert got == {"VC-0113": "no", "VC-0114": "yes", "VC-0105": None}  # VC-0105는 조기


def test_adjuvant_chemo_is_not_prior_therapy_for_hr_positive_her2_negative():
    # HR+/HER2- 전이성의 '이전 ChT'는 전이 후 항암이다. 보조 AC·paclitaxel을 이전 치료로 넣으면 "ChT 1차례 이상 뒤" 권고가
    # 끌려왔다 (VC-0113). 보조 내분비(AI)는 남기고, HER2 양성(VC-0110)의 보조 항암·항HER2는 그대로 둔다
    import json
    from pathlib import Path
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"

    def prior(case):
        _, patient, _ = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        return patient["prior_subclasses"] + patient["prior_classes"]

    p13 = prior("VC-0113")
    assert "AI_nonsteroidal" in p13 and not {"anthracycline", "taxane", "Chemotherapy"} & set(p13)
    assert {"anthracycline", "taxane"} <= set(prior("VC-0110"))


def test_early_history_from_confirmed_state():
    # 조기 보조 결정: 선행요법·면역항암 이력과 pCR을 검색 인자로 넘긴다. 선행 결정(VC-0121)과 전이성은 넘기지 않는다
    import json
    from pathlib import Path
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"
    got = {}
    for case in ("VC-0117", "VC-0118", "VC-0120", "VC-0121", "VC-0103"):
        record, patient, _ = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        a = search_args(record, **patient)
        got[case] = (a.get("neoadjuvant_received"), a.get("ici_received"), a.get("pcr"))
    assert got == {"VC-0117": ("yes", "yes", "no"), "VC-0118": ("no", None, None), "VC-0120": ("yes", "no", "yes"),
                   "VC-0121": (None, None, None), "VC-0103": (None, None, None)}


def test_her2_adjuvant_relapse_adds_second_line_search():
    # 보조 항HER2 종료 6개월 안 재발(DEEM-HER2ADC-6M met, VC-0112)이면 지침도 2차로 한 번 더 찾고 감점 인자는 yes,
    # not_met(VC-0110)이면 1차만 찾고 no
    import json
    from pathlib import Path
    from src.rag.query import search_args
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"
    got = {}
    for case in ("VC-0112", "VC-0110"):
        record, patient, lines = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        got[case] = (lines["guideline"], search_args(record, **patient).get("her2_adjuvant_relapse"))
    assert got == {"VC-0112": (["1L", "2L"], "yes"), "VC-0110": (["1L"], "no")}


def test_endocrine_class_terms_become_drugs_for_reimbursement_search():
    # 'ET'로만 적힌 내분비 권고(연장 ET cca75c 등)의 급여 행을 찾도록 내분비 약으로 푼다 (D 2026-11-03, VC-0119).
    # HR 양성만, LHRH는 폐경 전·이행기만, fulvestrant는 전이성만, ESR1 변이용 SERD는 넣지 않는다
    from src.rag.retrieve import endocrine_drugs
    pre = endocrine_drugs("Extended ET beyond 5 years should be considered", "HR+/HER2-", "locally_advanced", "premenopausal")
    post = endocrine_drugs("ET alone can be recommended", "HR+/HER2-", "metastatic", "postmenopausal")
    assert {"anastrozole", "letrozole", "exemestane", "tamoxifen", "goserelin", "leuprolide"} <= set(pre)
    assert "fulvestrant" not in pre and "goserelin" not in post and "fulvestrant" in post
    assert "elacestrant" not in post
    assert endocrine_drugs("ET alone", "TNBC", "metastatic", None) == []
    assert endocrine_drugs("T-DXd is recommended", "HR+/HER2-", "metastatic", "postmenopausal") == []


def test_prior_chemo_branch_gets_its_own_search():
    # 고식 항암 뒤 HR+/HER2- 3차 이후(VC-0114)만 'ChT 1차례 이상 뒤' 갈래를 따로 찾는다. 항암 전(VC-0113)은 아님
    import json
    from pathlib import Path
    from src.rag.query import PRIOR_CHEMO_QUERY, extra_search_args
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"
    got = {}
    for case in ("VC-0114", "VC-0113"):
        record, patient, _ = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        got[case] = any(a["query_text"] == PRIOR_CHEMO_QUERY and a["line"] == ">=3L"
                        for a in extra_search_args(record, top_k=3, **patient))
    assert got == {"VC-0114": True, "VC-0113": False}


def test_prior_chemo_branch_search_comes_first(index, monkeypatch):
    # 고식 항암 뒤 HR+/HER2- 3차 이후(VC-0114)는 'ChT 1차례 이상 뒤' 검색을 주 검색보다 먼저 한다 (결과 목록 맨 앞).
    # 그 검색이 없는 환자(VC-0103)는 주 검색이 처음이다
    from src.rag import searcher
    from src.rag.query import PRIOR_CHEMO_QUERY
    from src.rag.retrieve import retrieve_for_recommend
    base = BASE_DIR / "tests" / "fixtures" / "virtual_charts"
    real, calls = searcher.search_guidelines, []
    monkeypatch.setattr(searcher, "search_guidelines", lambda **kw: calls.append(kw) or real(**kw))
    for case, first_is_branch in (("VC-0114", True), ("VC-0103", False)):
        calls.clear()
        state = json.loads((base / case / "expected" / "confirmed_state.json").read_text(encoding="utf-8"))
        retrieve_for_recommend(state, rerank=False)
        assert (calls[0]["query_text"] == PRIOR_CHEMO_QUERY) is first_is_branch, case
        assert sum(kw["query_text"] == PRIOR_CHEMO_QUERY for kw in calls) == (1 if first_is_branch else 0)


def test_er_low_also_searches_tnbc_recommendations():
    # ER 저발현(VC-0124 조기, VC-0142 전이성)은 HR+/HER2- 주 검색에 더해 같은 질의로 TNBC 권고도 찾는다 (팀 안건 6-2).
    # ER 저발현이 아닌 HR+/HER2-(VC-0103)는 아니다
    import json
    from pathlib import Path
    from src.rag.query import extra_search_args
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts"
    got = {}
    for case in ("VC-0124", "VC-0142", "VC-0103"):
        record, patient, _ = from_confirmed_state(json.loads(
            (base / case / "expected/confirmed_state.json").read_text(encoding="utf-8")))
        got[case] = [a["subtype"] for a in extra_search_args(record, top_k=3, **patient)].count("TNBC")
    assert got == {"VC-0124": 1, "VC-0142": 1, "VC-0103": 0}


def test_er_low_tnbc_query_drops_er_low_phrase_and_adds_clinical_stage():
    # ER 저발현의 TNBC 추가 검색 질의는 'ER-/PgR-low'를 빼고 'TNBC'와 임상 병기를 붙인다 (VC-0124에서 tnbc-777c34를 못 찾음).
    # 주 질의는 그대로다
    import json
    from pathlib import Path
    from src.rag.query import extra_search_args, search_args
    from src.rag.retrieve import from_confirmed_state
    path = Path(__file__).resolve().parents[2] / "tests/fixtures/virtual_charts/VC-0124/expected/confirmed_state.json"
    record, patient, _ = from_confirmed_state(json.loads(path.read_text(encoding="utf-8")))
    assert patient["clinical_stage"] == "cT2 node-positive stage II"
    assert "ER-/PgR-low" in search_args(record, **patient)["query_text"]
    tnbc = [a for a in extra_search_args(record, top_k=3, **patient) if a["subtype"] == "TNBC"][0]
    assert "ER-/PgR-low" not in tnbc["query_text"] and tnbc["query_text"].endswith("TNBC cT2 node-positive stage II")


def test_chemo_class_recommendation_brings_chemo_only_rows(index, monkeypatch):
    # 'ChT'로만 적힌 권고(VC-0126 장기 부전 임박 5c55b4)가 나오면, 같은 병기·차수의 약이 모두 항암제인 급여 행을 더한다
    # (D 요청 2026-11-04). 표적·내분비가 섞인 행과 보조약 행은 더하지 않는다
    from src.rag import indexer, reimbursement_search, searcher
    from src.rag.retrieve import retrieve_for_recommend
    indexer.index_chunks([_reimb("r-pac", ["paclitaxel"], ["1L", "2L", ">=3L"]),
                          _reimb("r-bev-pac", ["bevacizumab", "paclitaxel"], ["1L"]),
                          _reimb("r-cape-2l", ["capecitabine"], ["2L"])])
    monkeypatch.setattr(reimbursement_search, "get_reimbursement_parents", lambda c: [])
    searcher.clear_search_cache()
    state = json.loads((BASE_DIR / "tests/fixtures/virtual_charts/VC-0126/expected/confirmed_state.json")
                       .read_text(encoding="utf-8"))
    real = searcher.search_guidelines
    crisis = {"chunk_id": "esmo-mbc-2026-05-luminal-1l-5c55b4", "chunk_kind": "recommendation", "drugs": [],
              "text": "Chemotherapy (ChT) can be recommended for patients with imminent organ failure at MBC diagnosis [V, B].",
              "doc_type": "guideline", "parent": None}
    monkeypatch.setattr(searcher, "search_guidelines",
                        lambda **kw: ([crisis] if kw.get("chunk_kind", "recommendation") == "recommendation" else [])
                        + real(**kw))
    guideline, reimbursement, only = retrieve_for_recommend(state, rerank=False, with_reimbursement_only=True)
    ids = {r["chunk_id"] for r in reimbursement}
    assert "r-pac" in ids and "r-bev-pac" not in ids and "r-cape-2l" not in ids  # 1차 세포독성 항암 행만
    assert next(r for r in reimbursement if r["chunk_id"] == "r-pac")["matched_by"] == "ChT"
    assert "r-pac" not in {r["chunk_id"] for r in only}


def test_locoregional_palliative_without_metastasis_is_out_of_scope(monkeypatch):
    # 원격 전이 없는 국소 재발의 고식 치료(recurrence_type locoregional_other)는 ESMO 권고가 없어 지침·급여를 넘기지 않는다.
    # 국소 재발 후 완치 목적 수술(locoregional_curative)은 수술후보조요법이라 그대로 찾는다 (팀 결정 2026-11-11)
    import copy, json
    from pathlib import Path
    from src.rag import retrieve as r
    from src.rag import searcher
    base = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "virtual_charts" / "VC-0109" / "expected"
    state = json.loads((base / "confirmed_state.json").read_text(encoding="utf-8"))
    item = {"scope": "current", "system": "locoregional_other", "confirmed": "locoregional_other", "status": "confirmed"}
    other = copy.deepcopy(state)
    other["items"]["recurrence_type"] = item
    curative = copy.deepcopy(state)
    curative["items"]["recurrence_type"] = {**item, "system": "locoregional_curative", "confirmed": "locoregional_curative"}
    assert r.out_of_scope_reason(other) == r.OUT_OF_SCOPE_LOCOREGIONAL
    assert r.out_of_scope_reason(curative) is None
    monkeypatch.setattr(searcher, "search_guidelines", lambda **kw: (_ for _ in ()).throw(AssertionError("검색하면 안 됨")))
    with pytest.warns(UserWarning, match="범위 밖"):
        assert r.retrieve_for_recommend(other, with_reimbursement_only=True) == ([], [], [])
    metastatic = copy.deepcopy(other)
    metastatic["items"]["setting.disease"]["confirmed"] = "metastatic"
    assert r.out_of_scope_reason(metastatic) is None  # 원격 전이가 있으면 MBC 권고를 찾는다
    # A #153: 같은 환자는 setting.phase = palliative로도 온다. 의사가 재발 유형만 고쳐도 phase가 palliative면 범위 밖
    phase_only = copy.deepcopy(curative)
    phase_only["items"]["setting.phase"] = {**item, "system": "palliative", "confirmed": "palliative"}
    assert r.out_of_scope_reason(phase_only) == r.OUT_OF_SCOPE_LOCOREGIONAL


def test_post_neoadjuvant_her2_decision_also_searches_neoadjuvant_rows():
    # HER2 양성이 선행 trastuzumab 뒤 수술 후 결정이면 급여는 선행 행도 찾는다 (D #184, 공고 9장 1. 가.: 수술 후 trastuzumab
    # ± pertuzumab은 받은 선행 요법 행으로 인정). 개발 사례로는 VC-0105·0120만 해당한다
    import json
    from pathlib import Path
    from src.rag.retrieve import decision_lines

    def item(value):
        return {"confirmed": value}
    neo_tchp = {"setting": "neoadjuvant", "drugs": ["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"]}
    her2 = {"setting.disease": item("early"), "subtype": item("HR-/HER2+"), "setting.phase": item("adjuvant"),
            "prior_regimens": item([neo_tchp])}
    assert decision_lines(her2) == {"guideline": ["adjuvant"], "reimbursement": ["adjuvant", "neoadjuvant"]}
    assert decision_lines({**her2, "setting.phase": item("neoadjuvant")})["reimbursement"] == ["neoadjuvant"]
    assert decision_lines({**her2, "subtype": item("TNBC")})["reimbursement"] == ["adjuvant"]       # HER2 음성
    no_trastuzumab = {**her2, "prior_regimens": item([{"setting": "neoadjuvant", "drugs": ["paclitaxel"]}])}
    assert decision_lines(no_trastuzumab)["reimbursement"] == ["adjuvant"]
    base = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "virtual_charts"
    hit = sorted(p.parts[-3] for p in base.glob("*/expected/confirmed_state.json")
                 if "neoadjuvant" in decision_lines(json.loads(p.read_text(encoding="utf-8"))["items"])["reimbursement"]
                 and json.loads(p.read_text(encoding="utf-8"))["items"]["setting.phase"].get("confirmed") == "adjuvant")
    assert hit == ["VC-0105", "VC-0120"]


def test_post_neoadjuvant_rows_keep_only_trastuzumab_rows():
    # 수술 후 결정에 더한 선행 행은 trastuzumab이 든 행만 (HER2 음성 선행 항암 행 bc-neo-her2neg-*는 빼기, 2026-12-02)
    from src.rag.retrieve import _post_neoadjuvant_rows_only
    rows = [{"chunk_id": "neo-her2pos", "line": ["neoadjuvant"], "drugs": ["docetaxel", "trastuzumab"]},
            {"chunk_id": "neo-her2neg", "line": ["neoadjuvant"], "drugs": ["docetaxel", "epirubicin"]},
            {"chunk_id": "adj", "line": ["adjuvant"], "drugs": ["docetaxel"]},
            {"chunk_id": "both", "line": ["neoadjuvant", "adjuvant"], "drugs": ["carboplatin"]},
            {"chunk_id": "any", "line": ["any"], "drugs": ["zoledronic acid"]}]
    post_neo = {"guideline": ["adjuvant"], "reimbursement": ["adjuvant", "neoadjuvant"]}
    assert [r["chunk_id"] for r in _post_neoadjuvant_rows_only(rows, post_neo)] == ["neo-her2pos", "adj", "both", "any"]
    neo_decision = {"guideline": ["neoadjuvant"], "reimbursement": ["neoadjuvant"]}
    assert _post_neoadjuvant_rows_only(rows, neo_decision) == rows   # 선행 결정이면 그대로


def test_menopause_is_used_only_for_hormone_receptor_positive_subtypes():
    # A #201부터 화면 1이 모든 아형에 폐경을 저장한다. C는 HR 양성(HR+/HER2-, HR+/HER2+)에만 쓴다: ESMO에서 폐경이 가르는
    # 권고는 내분비·OFS·보조 bisphosphonate뿐이고, TNBC 질의에 'pre- and perimenopausal'이 붙으면 'TNBC MBC'가 빠졌다
    import json
    from pathlib import Path
    from src.rag.retrieve import from_confirmed_state
    base = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "virtual_charts"
    for case, want in (("VC-0115", None), ("VC-0118", None), ("VC-0105", None), ("VC-0119", "premenopausal")):
        state = json.loads((base / case / "expected" / "confirmed_state.json").read_text(encoding="utf-8"))
        _, patient, _ = from_confirmed_state(state)
        assert patient["menopausal_status"] == want, case

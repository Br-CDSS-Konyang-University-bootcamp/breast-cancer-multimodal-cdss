"""수술 먼저 TNBC의 capecitabine 단독 (2026-12-11, TCGA 수술 먼저 TNBC 13명 1순위): ESMO EBC 보조 capecitabine은 선행 항암 뒤
잔존암 환자 권고라, 선행요법을 받지 않은 수술 후 결정에서는 capecitabine 단독 후보를 참고로 옮기고, 질문지에 안내를 넣는다.
선행요법을 받았거나 전이성·선행 결정·TNBC가 아니면 그대로. 청크 글은 모두 지어낸 테스트 문장이다.
team_project 폴더에서 python -m pytest tests/recommend/test_surgery_first_tnbc.py
"""
from datetime import date

from src.recommend.postprocess import postprocess
from src.recommend.prompt import SURGERY_FIRST_TNBC, build_prompt

TODAY = date(2026, 12, 11)
RECORD = {"patient_ref": "T", "subtype": "TNBC", "setting": {"disease": "early", "line": "adjuvant"},
          "records": [{"marker": "ER", "status": "negative", "reason": "test"}], "tests_needed": []}
CHUNK = {"chunk_id": "t-tnbc", "doc_type": "guideline", "source": "ESMO-EBC", "evidence": {"loe": "I", "gor": "A"},
         "drugs": ["capecitabine", "docetaxel", "cyclophosphamide"], "text": "TEST CHUNK (made up): ChT or capecitabine."}


def opt(therapy, drugs):
    return {"therapy": therapy, "drugs": drugs, "rationale": "권고된다 [t-tnbc].", "citations": ["t-tnbc"],
            "reimbursement": "no_criteria", "reimbursement_reason": "", "reimbursement_citations": []}


def run(record=RECORD, phase="adjuvant", neo=()):
    options = [opt("capecitabine", ["capecitabine"]), opt("Capecitabine for 6-8 cycles", []),
               opt("docetaxel + cyclophosphamide (TC)", ["docetaxel", "cyclophosphamide"])]
    return postprocess({"options": options}, record, [CHUNK], [], TODAY, phase=phase, neo_drugs=list(neo))


def test_capecitabine_alone_moved_for_surgery_first_tnbc():
    rec, log = run()
    assert [o["therapy"] for o in rec["options"]] == ["docetaxel + cyclophosphamide (TC)"]
    assert "참고 (선행요법 없이 수술 먼저, 잔존암 뒤 capecitabine 해당 없음): capecitabine" in rec["conflicts"]
    assert sum("잔존암 환자에게 주는 capecitabine 단독" in l for l in log) == 2


def test_capecitabine_kept_after_neoadjuvant_or_outside_rule():
    hr = {**RECORD, "subtype": "HR+/HER2-"}
    meta = {**RECORD, "setting": {"disease": "metastatic", "line": "1L"}}
    for kw in ({"neo": ["paclitaxel", "carboplatin"]}, {"phase": "neoadjuvant"}, {"record": hr}, {"record": meta, "phase": None}):
        rec, _ = run(**kw)
        assert "capecitabine" in {o["therapy"] for o in rec["options"]}, kw


def summary_prompt(phase, history=()):
    confirmed = {"items": {"setting.phase": {"confirmed": phase}}}
    state = {"fields": {"treatment_history": [{"drugs": ["paclitaxel"], "setting": s} for s in history]}}
    return build_prompt(state, RECORD, [CHUNK], [], confirmed)


def test_prompt_note_only_for_surgery_first_tnbc():
    assert SURGERY_FIRST_TNBC in summary_prompt("adjuvant")
    assert SURGERY_FIRST_TNBC not in summary_prompt("adjuvant", ["neoadjuvant"])
    assert SURGERY_FIRST_TNBC not in summary_prompt("neoadjuvant")
    assert SURGERY_FIRST_TNBC not in build_prompt({}, {**RECORD, "subtype": "HR+/HER2-"}, [CHUNK], [],
                                                 {"items": {"setting.phase": {"confirmed": "adjuvant"}}})

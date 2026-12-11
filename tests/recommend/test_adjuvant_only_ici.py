"""보조요법으로만 주는 면역항암제 (2026-12-10, TCGA 수술 먼저 TNBC): 수술 후 결정에서 선행요법으로 ICI를 받지 않았으면
ICI가 든 후보를 참고로 옮긴다 (ESMO EBC: 선행 ICI 없이 보조요법으로만 ICI를 주지 않음 [V, D]). 선행 ICI를 받았으면 수술 후
이어 주기라 남긴다 (VC-0117). 전이성과 선행 결정은 보지 않는다.
청크 글은 모두 지어낸 테스트 문장이다 (지침 원문을 옮기지 않는다).
team_project 폴더에서 python -m pytest tests/recommend/test_adjuvant_only_ici.py
"""
from datetime import date

from src.recommend.postprocess import postprocess

TODAY = date(2026, 12, 10)
RECORD = {"patient_ref": "T", "subtype": "TNBC", "setting": {"disease": "early", "line": "adjuvant"},
          "records": [{"marker": "ER", "status": "negative"}], "tests_needed": []}
CHUNK = {"chunk_id": "t-tnbc", "doc_type": "guideline", "source": "ESMO-EBC", "evidence": {"loe": "I", "gor": "A"},
         "drugs": ["pembrolizumab", "paclitaxel", "carboplatin", "docetaxel", "cyclophosphamide"],
         "text": "TEST CHUNK (made up): ChT, possibly with pembrolizumab."}


def opt(therapy, drugs):
    return {"therapy": therapy, "drugs": drugs, "rationale": f"권고된다 [{CHUNK['chunk_id']}].",
            "citations": [CHUNK["chunk_id"]], "reimbursement": "no_criteria", "reimbursement_reason": "",
            "reimbursement_citations": []}


OPTIONS = [opt("pembrolizumab", ["pembrolizumab"]),
           opt("paclitaxel + carboplatin + pembrolizumab", ["paclitaxel", "carboplatin", "pembrolizumab"]),
           opt("docetaxel + cyclophosphamide (TC)", ["docetaxel", "cyclophosphamide"])]


def run(disease="early", phase="adjuvant", neo=()):
    record = {**RECORD, "setting": {**RECORD["setting"], "disease": disease}}
    return postprocess({"options": [dict(o) for o in OPTIONS]}, record, [CHUNK], [], TODAY, phase=phase,
                       neo_drugs=list(neo))


def test_surgery_first_patient_gets_no_adjuvant_only_ici():
    rec, log = run()
    assert [o["therapy"] for o in rec["options"]] == ["docetaxel + cyclophosphamide (TC)"]
    assert "참고 (선행요법 면역항암제 없음, 보조요법으로만 ICI를 주지 않음): pembrolizumab" in rec["conflicts"]
    assert any(l.startswith("후보 삭제: pembrolizumab (수술 후 결정인데 선행요법으로 면역항암제를 받지 않아") for l in log)


def test_ici_kept_after_neoadjuvant_ici_or_in_neoadjuvant_decision():
    for kw in ({"neo": ["pembrolizumab", "paclitaxel", "carboplatin"]}, {"phase": "neoadjuvant"}):
        rec, _ = run(**kw)
        assert "pembrolizumab" in {d for o in rec["options"] for d in o["drugs"]}, kw


def test_rule_not_applied_to_metastatic():
    # 전이성 pembrolizumab은 PD-L1 규칙(검사 권고)이 따로 본다. 이 규칙의 삭제는 없어야 한다
    _, log = run(disease="metastatic", phase=None)
    assert not any("보조요법으로만" in l for l in log)


def test_ici_named_only_in_therapy_name_is_also_moved():
    rec, _ = postprocess({"options": [opt("Adjuvant pembrolizumab", [])]}, RECORD, [CHUNK], [], TODAY, phase="adjuvant",
                         neo_drugs=[])
    assert rec["options"] == []


def test_ici_named_only_in_class_name_therapy_is_moved():
    """약 목록이 비고 인용 청크에도 ICI가 없는 계열 이름 후보 (2026-12-11 VH-T0226 'taxane-carboplatin followed by AC/EC with
    pembrolizumab'). 요법 이름 검사의 정규식 \\b가 백스페이스 문자로 들어가 있어 걸러지지 않았다 (#222 pembrolizumab 1순위 36명)."""
    leaf = {**CHUNK, "chunk_id": "t-leaf", "drugs": ["olaparib"], "text": "TEST CHUNK (made up): surgery, then ChT."}
    o = {**opt("taxane-carboplatin followed by AC/EC with pembrolizumab", None), "rationale": "권고된다 [t-leaf].",
         "citations": ["t-leaf"]}
    rec, log = postprocess({"options": [o]}, RECORD, [leaf], [], TODAY, phase="adjuvant", neo_drugs=[])
    assert rec["options"] == []
    assert any("보조요법으로만 pembrolizumab" in l for l in log)

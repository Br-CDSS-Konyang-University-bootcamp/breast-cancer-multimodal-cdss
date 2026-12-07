"""선행요법으로 받은 항암 다시 주기 (2026-12-07, VC-0105): 수술 후 결정에서 선행으로 받은 항암 약이나 같은 세부 계열
(taxane·anthracycline) 약은 후보에서 빼고 남은 약만 남긴다 (받은 항암뿐이면 참고로, A 결정 VC-0117). 펼친 조합은 그
조합만 뺀다. 전이(고식)와 선행 결정은 보지 않는다.
청크 글은 모두 지어낸 테스트 문장이다 (지침 원문을 옮기지 않는다).
team_project 폴더에서 python -m pytest tests/recommend/test_readministration.py
"""
from datetime import date

from src.recommend.postprocess import _drop_readministered, postprocess

TODAY = date(2026, 12, 7)
NEO = ["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"]   # VC-0105 선행요법 (TCHP)
RECORD = {"patient_ref": "T", "subtype": "HR-/HER2+", "setting": {"disease": "early", "line": "adjuvant"},
          "records": [{"marker": "HER2", "status": "positive"}], "tests_needed": []}
CHUNK = {"chunk_id": "t-her2-adj", "doc_type": "guideline", "source": "ESMO-EBC", "evidence": {"loe": "I", "gor": "A"},
         "drugs": ["trastuzumab emtansine", "paclitaxel", "epirubicin", "fluorouracil", "cyclophosphamide",
                   "trastuzumab", "pertuzumab"],
         "text": "TEST CHUNK (made up): T-DM1, or anthracycline-based ChT with trastuzumab and pertuzumab."}


def opt(therapy, drugs):
    return {"therapy": therapy, "drugs": drugs, "rationale": f"권고된다 [{CHUNK['chunk_id']}].",
            "citations": [CHUNK["chunk_id"]], "reimbursement": "no_criteria", "reimbursement_reason": "",
            "reimbursement_citations": []}


OPTIONS = [opt("T-DM1", ["trastuzumab emtansine"]),
           opt("paclitaxel + HP", ["paclitaxel", "trastuzumab", "pertuzumab"]),
           opt("FEC + HP", ["fluorouracil", "epirubicin", "cyclophosphamide", "trastuzumab", "pertuzumab"])]


def run(disease="early", phase="adjuvant", neo=NEO):
    record = {**RECORD, "setting": {**RECORD["setting"], "disease": disease}}
    return postprocess({"options": [dict(o) for o in OPTIONS]}, record, [CHUNK], [], TODAY, phase=phase, neo_drugs=neo)


def test_same_taxane_after_neoadjuvant_is_taken_out():
    rec, log = run()
    # paclitaxel은 받은 docetaxel과 같은 taxane이라 빼고 HP만 남는다 (이름도 남은 약으로). 받지 않은 anthracycline 계열은 그대로
    assert [(o["therapy"], o["drugs"]) for o in rec["options"]] == [
        ("T-DM1", ["trastuzumab emtansine"]), ("trastuzumab + pertuzumab", ["trastuzumab", "pertuzumab"]),
        ("FEC + HP", ["fluorouracil", "epirubicin", "cyclophosphamide", "trastuzumab", "pertuzumab"])]
    assert "paclitaxel + HP: 선행요법으로 이미 받은 항암 paclitaxel은 빼고 trastuzumab + pertuzumab만 남김" in rec["conflicts"]


def test_only_received_chemo_moves_to_reference():
    rec = postprocess({"options": [opt("weekly paclitaxel", ["paclitaxel"])]}, RECORD, [CHUNK], [], TODAY,
                      phase="adjuvant", neo_drugs=NEO)[0]
    assert rec["options"] == [] and rec["conflicts"] == ["참고 (선행요법으로 이미 받은 항암 paclitaxel): weekly paclitaxel"]


def test_not_applied_to_metastatic_neoadjuvant_or_no_history():
    for kw in ({"disease": "metastatic"}, {"phase": "neoadjuvant"}, {"neo": []}):
        rec, _ = run(**kw)
        assert [len(o["drugs"]) for o in rec["options"]] == [1, 3, 5], kw


def test_expanded_candidates_drop_only_received_combos():
    rec, log = {"conflicts": ["Taxane: 계열 이름이라 약 조합 2개 중 하나를 고를 것"]}, []
    cands = [{"drugs": ["docetaxel"], "reimbursement": "covered", "reimbursement_citations": ["r1"]},
             {"drugs": ["capecitabine"], "reimbursement": "covered", "reimbursement_citations": ["r2"]}]
    mixed = {"therapy": "ChT", "drugs": [], "candidates": cands}
    kept = _drop_readministered([mixed], {"docetaxel"}, rec, log)
    assert kept == [mixed] and [c["drugs"] for c in mixed["candidates"]] == [["capecitabine"]]
    assert "조합 1개 뺌" in log[0]
    only = {"therapy": "Taxane", "drugs": [], "candidates": [cands[0], {**cands[0], "drugs": ["nab-paclitaxel"]}]}
    assert _drop_readministered([only], {"docetaxel"}, rec, log) == []
    assert rec["conflicts"] == ["참고 (선행요법으로 이미 받은 항암 docetaxel·nab-paclitaxel): Taxane"]

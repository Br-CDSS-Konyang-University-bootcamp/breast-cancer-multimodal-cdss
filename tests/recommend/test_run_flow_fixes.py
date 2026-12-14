# tests/recommend/test_run_flow_fixes.py
# A 전달 handoff_recommend_options_to_B_2026-11-03.md §5.3 (46건 run_flow, 후보 0개 사례).
# 청크 글은 모두 지어낸 테스트 문장이다.
from datetime import date

from jsonschema import Draft202012Validator

from src.recommend.llm_link import answer_schema
from src.recommend.pipeline import recommend_state
from src.recommend.postprocess import postprocess

TODAY = date(2026, 11, 4)
RECORD = {"patient_ref": "T", "subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"},
          "records": [], "tests_needed": []}
PARENT = "esmo-ebc-2024-02-hrpos"
KID1 = {"chunk_id": "esmo-ebc-2024-02-hrpos-aaa111", "doc_type": "guideline", "source": "ESMO-EBC",
        "evidence": {"loe": "I", "gor": "A"}, "drugs": ["tamoxifen"], "parent": {"chunk_id": PARENT, "text": "x"},
        "text": "TEST CHUNK (made up): tamoxifen."}
KID2 = {**KID1, "chunk_id": "esmo-ebc-2024-02-hrpos-bbb222", "drugs": ["letrozole"], "text": "TEST CHUNK: letrozole."}
INDEX_STATUS = {"booklet_date": "2026-11-01", "overlay_notices": [], "scheduled_count": 0, "in_progress_count": 0}


def opt(**kw):
    o = {"therapy": "letrozole", "drugs": ["letrozole"], "rationale": f"권고된다 [{PARENT}].", "citations": [PARENT],
         "reimbursement": "covered", "reimbursement_reason": "", "reimbursement_citations": []}
    o.update(kw)
    return o


def test_answer_schema_accepts_option_with_empty_reimbursement_citations():
    """VC-0110·0114·0116: 급여 분류가 있는데 급여 인용이 비어 답 전체가 버려지던 것."""
    answer = {"options": [opt()], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    assert not list(Draft202012Validator(answer_schema()).iter_errors(answer))
    rec, log, errors = recommend_state({}, RECORD, [KID1, KID2], [], lambda p: answer, INDEX_STATUS, "fake", TODAY)
    assert errors == [] and rec["options"][0]["reimbursement"] == "no_criteria"   # 최종 결과는 전체 스키마 통과


def test_parent_id_citation_becomes_child_with_option_drug():
    """VC-0134: 부모(소단원) ID를 인용해 후보가 지워지던 것."""
    rec, log = postprocess({"options": [opt()]}, RECORD, [KID1, KID2], [], TODAY)
    o = rec["options"][0]
    assert o["citations"] == [KID2["chunk_id"]] and o["rationale"] == f"권고된다 [{KID2['chunk_id']}]."
    assert any("소단원 ID 인용을 자식 청크로" in m for m in log)


def test_empty_llm_options_logged():
    answer = {"options": [], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    _, log, errors = recommend_state({}, RECORD, [KID1], [], lambda p: answer, INDEX_STATUS, "fake", TODAY)
    assert errors == [] and "LLM이 후보를 내지 않음 (out_of_scope도 false)" in log



# A 공유 team_report_run_flow_2026-11-05.md §4 B-1·B-2·B-4·B-5
def test_answer_schema_keeps_citation_minimum():
    """B-1: 지침 근거(citations) 1개 이상은 LLM 답 양식에 남긴다 (Ollama가 이 양식대로 쓰게 함)."""
    schema = answer_schema()
    assert schema["properties"]["options"]["items"]["properties"]["citations"].get("minItems") == 1
    assert "minItems" not in schema["properties"]["options"]["items"]["properties"]["reimbursement_citations"]


def test_retry_once_when_all_options_deleted_and_counts_only():
    """B-1: 주 후보가 모두 지워지면 한 번 다시 묻는다. B-2: 답 원문 대신 숫자만 기록한다."""
    seen = []
    # 받은 청크에 없는 약이라 근거를 붙여 살릴 수도 없는 후보
    no_cite = opt(therapy="exemestane", drugs=["exemestane"], rationale="근거 없이 권고된다.", citations=[],
                  reimbursement="no_criteria")
    good = opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]], reimbursement="no_criteria")

    def llm(prompt):
        seen.append(prompt)
        options = [no_cite] if len(seen) == 1 else [good]
        return {"options": options, "tests_needed": [], "out_of_scope": False, "conflicts": []}
    rec, log, errors = recommend_state({}, RECORD, [KID1, KID2], [], llm, INDEX_STATUS, "fake", TODAY)
    assert errors == [] and len(seen) == 2 and "[다시 쓰기]" in seen[1] and KID2["chunk_id"] in seen[1]
    assert [o["therapy"] for o in rec["options"]] == ["letrozole"]
    assert "주 후보가 모두 지워져 LLM에 한 번 다시 물음" in log
    counts = [m for m in log if m.startswith("LLM 답:")]
    assert counts[0] == ("LLM 답: 주 후보 1개, citations 칸이 빈 후보 1개, 근거 문장에 [ID]가 없는 후보 1개, "
                         "받은 지침 청크 ID를 하나도 인용하지 않은 후보 1개")
    assert not any("근거 없이 권고된다" in m for m in log)          # 답 내용은 남기지 않음


def test_no_retry_when_some_option_survives():
    calls = []

    def llm(prompt):
        calls.append(1)
        return {"options": [opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]],
                                reimbursement="no_criteria")],
                "tests_needed": [], "out_of_scope": False, "conflicts": []}
    recommend_state({}, RECORD, [KID1, KID2], [], llm, INDEX_STATUS, "fake", TODAY)
    assert len(calls) == 1


def test_duplicate_options_merged():
    """B-4: 약이 같은(약이 없으면 이름이 같은) 후보는 하나로 합친다."""
    a = opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]], reimbursement="no_criteria")
    b = {**a, "therapy": "Letrozole"}
    c = opt(therapy="ET alone", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}].", citations=[KID1["chunk_id"]],
            reimbursement="no_criteria")
    rec, log = postprocess({"options": [a, b, c, dict(c)]}, RECORD, [KID1, KID2], [], TODAY)
    assert [o["therapy"] for o in rec["options"]] == ["letrozole", "ET alone"]
    assert sum("같은 요법이라 앞 후보와 합침" in m for m in log) == 2


def test_cite_received_chunk_with_the_drug():
    """B-5: 인용한 청크에 약이 없지만 받은 다른 청크에 있으면 그 청크를 근거에 더한다 (VC-0127)."""
    o = opt(rationale=f"권고된다 [{KID1['chunk_id']}].", citations=[KID1["chunk_id"]], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o]}, RECORD, [KID1, KID2], [], TODAY)
    # B-10: 약이 없는 KID1 인용은 빠지고, 문장 안 인용도 약이 든 KID2로 바뀐다
    assert rec["options"][0]["citations"] == [KID2["chunk_id"]]
    assert rec["options"][0]["rationale"] == f"권고된다 [{KID2['chunk_id']}]."
    assert any("그 약이 든 받은 청크를 근거에 더함" in m for m in log)


# A 공유 2026-11-05 §6.4 B-8·B-9·B-10·B-11
EARLY_REC = {"patient_ref": "T", "subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"},
             "records": [{"marker": "gBRCA1", "status": "positive", "reason": "테스트"}], "tests_needed": []}
ABE = {**KID1, "chunk_id": "esmo-ebc-hrpos-abe", "drugs": ["abemaciclib", "letrozole"], "text": "TEST: abemaciclib + ET."}
OLA = {**KID1, "chunk_id": "esmo-ebc-hrpos-ola", "drugs": ["olaparib"], "text": "TEST: adjuvant olaparib."}
BIS = {**KID1, "chunk_id": "esmo-ebc-hrpos-bis", "drugs": ["zoledronic acid", "clodronate"],
       "text": "TEST: adjuvant bisphosphonates."}


def test_neoadjuvant_drops_post_surgery_drugs_and_low_risk_drops_abemaciclib():
    """B-11: 선행 결정에는 수술 뒤 약을 내지 않고, 고위험이 아니면 abemaciclib을 내지 않는다."""
    o_abe = opt(therapy="abemaciclib + letrozole", drugs=["abemaciclib", "letrozole"],
                rationale=f"권고된다 [{ABE['chunk_id']}].", citations=[ABE["chunk_id"]], reimbursement="no_criteria")
    o_ola = opt(therapy="olaparib", drugs=["olaparib"], rationale=f"권고된다 [{OLA['chunk_id']}].",
                citations=[OLA["chunk_id"]], reimbursement="no_criteria")
    o_ext = opt(therapy="Extended ET beyond 5 years", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}].",
                citations=[KID1["chunk_id"]], reimbursement="no_criteria")
    o_let = opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]], reimbursement="no_criteria")
    chunks = [KID1, KID2, ABE, OLA]
    rec, log = postprocess({"options": [o_abe, o_ola, o_ext, o_let]}, EARLY_REC, chunks, [], TODAY, phase="neoadjuvant")
    assert [o["therapy"] for o in rec["options"]] == ["letrozole"]
    assert sum("선행요법 결정이라" in m for m in log) == 3
    rec, log = postprocess({"options": [o_abe, o_let]}, EARLY_REC, chunks, [], TODAY, phase="adjuvant",
                           high_risk_early={"hira": "no", "esmo": "no"})
    assert [o["therapy"] for o in rec["options"]] == ["letrozole"] and any("고위험 조기" in m for m in log)
    rec, _ = postprocess({"options": [o_abe]}, EARLY_REC, chunks, [], TODAY, phase="adjuvant",
                         high_risk_early={"hira": "yes", "esmo": "yes"})
    assert [o["therapy"] for o in rec["options"]] == ["abemaciclib + letrozole"]


def test_unrelated_bisphosphonate_citation_dropped_and_supportive_purity():
    """B-10: 골 보호제가 아닌 후보의 골 보호제 청크 인용은 빼고, 보조 칸에 내분비요법이 섞이면 지운다."""
    o = opt(therapy="ET alone", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}]. 뼈도 본다 [{BIS['chunk_id']}].",
            citations=[KID1["chunk_id"], BIS["chunk_id"]], reimbursement="no_criteria")
    mixed = opt(therapy="ET + bisphosphonate", drugs=[], rationale=f"권고된다 [{BIS['chunk_id']}].",
                citations=[BIS["chunk_id"]], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o], "supportive_options": [mixed]}, EARLY_REC, [KID1, BIS], [], TODAY,
                           phase="adjuvant")
    assert rec["options"][0]["citations"] == [KID1["chunk_id"]]
    assert rec["options"][0]["rationale"] == f"권고된다 [{KID1['chunk_id']}]."
    assert rec["supportive_options"] == [] and any("보조 약물 칸에는 골 보호제만" in m for m in log)


def test_prompt_has_phase_risk_deemed_and_positive_markers():
    """B-8·B-9·B-11: 수술 전후, 위험도, 간주 규칙, 양성 바이오마커를 질문지에 넣는다."""
    from src.recommend.prompt import build_prompt
    confirmed = {"items": {"setting.phase": {"confirmed": "adjuvant"},
                           "high_risk_early": {"confirmed": {"hira": "no", "esmo": "no"}},
                           "deemed_lines": {"confirmed": {"DEEM-HER2ADC-6M": "met", "DEEM-SG-1Y": "not_met"}}}}
    text = build_prompt({}, EARLY_REC, [KID1], [], confirmed)
    assert '"phase": "adjuvant"' in text and '"esmo": "no"' in text
    assert '"deemed_lines_met": ["DEEM-HER2ADC-6M"]' in text and '"positive_markers": ["gBRCA1"]' in text
    # 지시문에는 특정 약 이름 예시를 넣지 않는다 (과적합 방지, 2026-11-06)
    instructions = text.split("[환자]")[0]
    assert "T-DXd" not in instructions and "PARP" not in instructions and "abemaciclib" not in instructions



def test_class_name_option_gets_class_rows_and_unverified():
    """B-12 (D 의견 2026-11-05, VC-0118): 'systemic ChT'처럼 약을 정하지 않은 후보는 항암제만으로 된 급여 행을 붙이고
    '급여(약 확인 필요)'. 내분비·표적 약이 섞인 행은 붙이지 않는다."""
    chemo = {**KID1, "chunk_id": "esmo-ebc-tnbc-cht", "drugs": [], "text": "TEST: systemic ChT for 6-8 cycles."}

    def row(cid, drugs):
        return {"chunk_id": cid, "doc_type": "reimbursement", "source": "HIRA-booklet", "drugs": drugs, "text": "지어낸 행",
                "reimbursement": {"source_type": "baseline", "notice_no": "x", "effective_from": "2026-11-01"}}
    rows = [row("adj-r10-ac", ["doxorubicin", "cyclophosphamide"]), row("adj-r17-tc", ["docetaxel", "cyclophosphamide"]),
            row("adj-r01-ana", ["anastrozole"]), row("pal-tras", ["paclitaxel", "trastuzumab"])]
    o = opt(therapy="6-8 cycles systemic ChT", drugs=[], rationale=f"권고된다 [{chemo['chunk_id']}].",
            citations=[chemo["chunk_id"]], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o]}, RECORD, [chemo], rows, TODAY)
    out = rec["options"][0]
    assert out["reimbursement"] == "covered_conditions_unverified"
    assert out["reimbursement_citations"] == ["adj-r10-ac", "adj-r17-tc"]
    # 2026-11-18: 조기 HR+/HER2-의 ChT는 사전 허용 범주(anthracycline·taxane·cyclophosphamide) 행으로 펼친다
    assert out["reimbursement_reason"].startswith("약 조합 2개로 펼쳐 판정")
    assert {tuple(c["drugs"]) for c in out["candidates"]} == {("doxorubicin", "cyclophosphamide"), ("docetaxel", "cyclophosphamide")}


# B·C 합의 (2026-11-05): 안전 검사 ③·⑥, 수술 후 bisphosphonate 보조 칸(B-6), 약 확인 필요 개수(B-12)
from src.recommend.safety import safety_violations

HER2_REC = {"patient_ref": "T", "subtype": "HR-/HER2+", "setting": {"disease": "metastatic", "line": "1L"},
            "records": [{"marker": "HER2", "status": "positive", "reason": "t"}], "tests_needed": []}


def her2_opt(drugs):
    return {"therapy": " + ".join(drugs), "drugs": drugs, "rationale": "권고 [x].", "citations": ["x"]}


def test_safety_trastuzumab_continuation_and_early_relapse():
    progressed = {"index_day": 900, "fields": {"treatment_history": [
        {"drugs": ["docetaxel", "trastuzumab", "pertuzumab"], "setting": "palliative", "start_day": 100,
         "stop_reason": "progression"}]}}
    rules = lambda rec, ps: [v["rule"] for v in safety_violations(rec, HER2_REC, ps)]
    # 새 짝 약과 trastuzumab을 이어 쓰면 위반 아님, 같은 요법 반복은 위반
    assert rules({"options": [her2_opt(["tucatinib", "trastuzumab", "capecitabine"])]}, progressed) == []
    assert rules({"options": [her2_opt(["trastuzumab", "pertuzumab"])]}, progressed) == ["progressed_drug_again"]
    early = {"index_day": 500, "fields": {
        "deemed_lines": [{"rule_id": "DEEM-HER2ADC-6M", "status": "met"}],
        "treatment_history": [
            {"drugs": ["paclitaxel", "trastuzumab"], "setting": "adjuvant", "start_day": 10, "stop_reason": "planned_switch"},
            {"drugs": ["trastuzumab"], "setting": "adjuvant", "start_day": 100, "stop_reason": "completed"}]}}
    assert rules({"options": [her2_opt(["paclitaxel", "trastuzumab"])]}, early) == ["early_relapse_same_her2_regimen"]
    assert rules({"options": [her2_opt(["trastuzumab deruxtecan"])]}, early) == []
    no_deem = {**early, "fields": {**early["fields"], "deemed_lines": []}}
    assert rules({"options": [her2_opt(["paclitaxel", "trastuzumab"])]}, no_deem) == []


def test_early_bisphosphonate_fill_conditions():
    """B-6: 수술 후 + HR+/HER2- + (폐경 후 또는 OFS)면 bisphosphonate 청크로 보조 칸을 채운다."""
    rec_hr = {**RECORD, "subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"}}
    bis = {**KID1, "chunk_id": "esmo-ebc-hrpos-bis", "setting": ["early"], "drugs": ["zoledronic acid", "clodronate"],
           "text": "TEST: bisphosphonates such as zoledronic acid."}
    let = opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]], reimbursement="no_criteria")

    def sup(**kw):
        rec, _ = postprocess({"options": [dict(let)]}, rec_hr, [KID1, KID2, bis], [], TODAY, **kw)
        return [o["therapy"] for o in rec["supportive_options"]]
    filled = ["zoledronic acid", "bisphosphonates 계열 (clodronate 중 하나)"]
    assert sup(phase="adjuvant", menopausal="postmenopausal") == filled
    assert sup(phase="adjuvant", menopausal="premenopausal", ofs=True) == filled
    assert sup(phase="adjuvant", menopausal="premenopausal") == []           # 폐경 전, OFS 없음
    assert sup(phase="neoadjuvant", menopausal="postmenopausal") == []       # 선행 결정
    rec, _ = postprocess({"options": [dict(let)]}, {**rec_hr, "subtype": "HR+/HER2+"}, [KID1, KID2, bis], [], TODAY,
                         phase="adjuvant", menopausal="postmenopausal")
    assert rec["supportive_options"] == []                                    # v0.1은 HR+/HER2-만



def test_reimbursement_id_only_option_kept_and_non_drug_moved_to_note():
    """B-13: 급여 행 ID만 인용한 맞는 약은 지침 청크를 붙여 살린다. B-14: 약이 아닌 후보는 참고로 옮긴다."""
    reimb = [{"chunk_id": "bc-adj-r18", "doc_type": "reimbursement", "source": "HIRA-booklet", "drugs": ["letrozole"],
              "text": "지어낸 행", "reimbursement": {"source_type": "baseline", "notice_no": "x", "effective_from": "2026-11-01"}}]
    o = opt(rationale="권고된다 [bc-adj-r18].", citations=[], reimbursement="no_criteria")
    mdt = opt(therapy="MDT discussion", drugs=[], rationale=f"논의한다 [{KID1['chunk_id']}].", citations=[KID1["chunk_id"]],
              reimbursement="no_criteria")
    rec, log = postprocess({"options": [o, mdt]}, RECORD, [KID1, KID2], reimb, TODAY)
    assert [x["therapy"] for x in rec["options"]] == ["letrozole"]
    assert rec["options"][0]["citations"] == [KID2["chunk_id"]]
    assert rec["options"][0]["rationale"].startswith(f'지침 권고: "TEST CHUNK: letrozole" [{KID2['chunk_id']}].')
    assert "참고 (약 후보 아님): MDT discussion" in rec["conflicts"]


# D 확인 (2026-11-12): 사유 없는 범위 밖 판정, 약어, 계열 이름 후보
def test_out_of_scope_without_reason_retried():
    seen = []

    def llm(prompt):
        seen.append(prompt)
        if len(seen) == 1:
            return {"options": [], "tests_needed": [], "out_of_scope": True, "out_of_scope_reason": None, "conflicts": []}
        return {"options": [opt(rationale=f"권고된다 [{KID2['chunk_id']}].", citations=[KID2["chunk_id"]],
                                reimbursement="no_criteria")],
                "tests_needed": [], "out_of_scope": False, "conflicts": []}
    rec, log, errors = recommend_state({}, RECORD, [KID1, KID2], [], llm, INDEX_STATUS, "fake", TODAY)
    assert errors == [] and len(seen) == 2 and "out_of_scope를 true로 했다" in seen[1]
    assert "options를 비워 두지 않는다" in seen[1] and KID2["chunk_id"] in seen[1].split("[다시 쓰기]")[1]
    assert rec["out_of_scope"] is False and [o["therapy"] for o in rec["options"]] == ["letrozole"]
    # 다시 물어도 사유 없이 범위 밖이면 이유를 '확인 필요'로 남긴다
    rec, log, errors = recommend_state({}, RECORD, [KID1], [], lambda p: {"options": [], "tests_needed": [], "out_of_scope": True,
                                 "out_of_scope_reason": None, "conflicts": []}, INDEX_STATUS, "fake", TODAY)
    assert errors == [] and rec["out_of_scope_reason"] == "LLM이 사유 없이 범위 밖으로 답함 (확인 필요)"


def test_abbreviation_and_class_word_options_kept():
    dato = {**KID1, "chunk_id": "esmo-mbc-dato", "drugs": ["datopotamab deruxtecan"], "text": "TEST: Dato-DXd."}
    parp = {**KID1, "chunk_id": "esmo-mbc-parp", "drugs": ["olaparib", "talazoparib"], "text": "TEST: PARP inhibitors."}
    rec_m = {**RECORD, "setting": {"disease": "metastatic", "line": "2L"},
             "records": [{"marker": "gBRCA1", "status": "positive", "reason": "t"}]}
    o1 = opt(therapy="Dato-DXd", drugs=[], rationale=f"권고 [{dato['chunk_id']}].", citations=[dato["chunk_id"]],
             reimbursement="no_criteria")
    o2 = opt(therapy="PARP 억제제 단독 요법", drugs=[], rationale=f"권고 [{parp['chunk_id']}].",
             citations=[parp["chunk_id"]], reimbursement="no_criteria")
    o3 = opt(therapy="Radiotherapy to bone", drugs=[], rationale=f"권고 [{parp['chunk_id']}].",
             citations=[parp["chunk_id"]], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o1, o2, o3]}, rec_m, [dato, parp], [], TODAY)
    assert [(o["therapy"], o["drugs"]) for o in rec["options"]] == [("Dato-DXd", ["datopotamab deruxtecan"]),
                                                                    ("PARP 억제제 단독 요법", [])]
    assert any("PARP 억제제 단독 요법: 요법 이름에 계열 이름" in c for c in rec["conflicts"])
    assert "참고 (약 후보 아님): Radiotherapy to bone" in rec["conflicts"]


def test_typo_chunk_id_is_repaired():
    """받지 않은 ID가 받은 ID 하나의 오타면 고쳐서 후보를 살린다 (20261116 VC-0124 'hrpos-05ca0c8d' → 'hrpos-ca0c8d').
    맞는 ID가 둘 이상이거나 앞부분이 다르면 고치지 않는다."""
    typo = KID2["chunk_id"].replace("bbb222", "05bbb222")
    o = opt(rationale=f"권고된다 [{typo}].", citations=[typo], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o]}, RECORD, [KID1, KID2], [], TODAY)
    assert rec["options"][0]["citations"] == [KID2["chunk_id"]]
    assert rec["options"][0]["rationale"] == f"권고된다 [{KID2['chunk_id']}]."
    assert any("청크 ID 오타를 받은 ID로 고침" in m for m in log)
    other = opt(rationale="권고된다 [esmo-mbc-2026-05-hrpos-bbb222].", citations=["esmo-mbc-2026-05-hrpos-bbb222"],
                reimbursement="no_criteria")
    rec, log = postprocess({"options": [other]}, RECORD, [KID1, KID2], [], TODAY)
    assert not any("오타" in m for m in log)                       # 앞부분(문서·절)이 다르면 오타로 보지 않는다
    doubled = KID2["chunk_id"].replace("hrpos-", "hrpos-02-hrpos-")  # 앞부분을 두 번 적음 (20261117_fix VC-0121)
    o = opt(rationale=f"권고된다 [{doubled}].", citations=[doubled], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o]}, RECORD, [KID1, KID2], [], TODAY)
    assert rec["options"][0]["citations"] == [KID2["chunk_id"]]


def test_neoadjuvant_drops_class_name_post_surgery_options():
    """계열 이름 후보는 약 목록이 비어 있어도 요법 이름의 abemaciclib·olaparib로 선행 결정에서 뺀다
    (20261116 VC-0121·0124). 이름의 'Adjuvant'는 보지 않는다 (선행 항암 후 ET를 잘못 이름 붙인 정답이 지워짐)."""
    o_abe = opt(therapy="Abemaciclib for 2 years + ET", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}].",
                citations=[KID1["chunk_id"]], reimbursement="no_criteria")
    o_adj = opt(therapy="Adjuvant Endocrine Therapy (ET)", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}].",
                citations=[KID1["chunk_id"]], reimbursement="no_criteria")
    o_neo = opt(therapy="Neoadjuvant ChT followed by ET", drugs=[], rationale=f"권고된다 [{KID1['chunk_id']}].",
                citations=[KID1["chunk_id"]], reimbursement="no_criteria")
    rec, log = postprocess({"options": [o_abe, o_adj, o_neo]}, EARLY_REC, [KID1, KID2], [], TODAY, phase="neoadjuvant")
    assert [o["therapy"] for o in rec["options"]] == ["Adjuvant Endocrine Therapy (ET)", "Neoadjuvant ChT followed by ET"]
    assert sum("선행요법 결정이라" in m for m in log) == 1


# 2026-11-18 넓은 계열(ET·ChT) 펼치기 (B 사전 data/dictionaries/class_candidates.csv)
def _broad(therapy, rows, **ctx):
    from src.recommend.postprocess import _broad_candidates
    base = {"disease": "early", "subtype": "HR+/HER2-", "menopausal": "premenopausal", "high_risk": "yes",
            "phase": "adjuvant", "prior_chemo": False}
    return _broad_candidates({"therapy": therapy, "drugs": []}, {r["chunk_id"]: r for r in rows}, TODAY, None,
                             {**base, **ctx})


def _row(cid, drugs, subtype=("any",)):
    return {"chunk_id": cid, "doc_type": "reimbursement", "source": "HIRA-booklet", "drugs": drugs, "subtype": list(subtype),
            "text": "지어낸 행", "reimbursement": {"source_type": "baseline", "notice_no": "x", "effective_from": "2026-11-01"}}


def test_broad_et_by_menopause_and_risk():
    """ET는 폐경 상태·고위험으로 요법을 고른다. 약이 정확히 같은 행만 써서, abemaciclib 병용 행으로 판정하지 않는다."""
    combo = _row("cdk-tam-abe", ["tamoxifen", "abemaciclib"])                              # 병용 행: 단독과 맞추지 않음
    combo["reimbursement"]["stage"] = "combination"
    combo["reimbursement"]["combination"] = {"added_drug": ["abemaciclib"]}
    cands, _ = _broad("Endocrine Therapy (ET)", [combo])
    drugs = {tuple(sorted(c["drugs"])) for c in cands}
    assert ("tamoxifen",) in drugs and ("goserelin", "tamoxifen") in drugs   # 폐경 전 고위험: OFS 포함
    assert ("leuprolide", "tamoxifen") in drugs   # LHRH 약은 조합마다 하나 (화면 2에서 고름, 2026-11-26)
    assert all(c["reimbursement_basis"] == "no_matching_row" for c in cands)
    # 보조 내분비 행은 요법이 tamoxifen 단독이고 abemaciclib은 각주(병용 시 본인부담)로 붙은 약이다 (공고 인쇄 p.51~52)
    adj = _row("adj-tam", ["tamoxifen", "abemaciclib"])
    adj["reimbursement"]["stage"] = "adjuvant"
    adj["reimbursement"]["combination"] = {"added_drug": ["abemaciclib"], "base_regimen": ["tamoxifen"]}
    cands, _ = _broad("ET", [adj])
    tam = next(c for c in cands if c["drugs"] == ["tamoxifen"])
    assert tam["reimbursement_citations"] == ["adj-tam"] and tam["reimbursement_basis"] == "conditions_unverified"
    rows = [combo]
    cands, _ = _broad("ET", rows, high_risk="no")
    assert {tuple(sorted(c["drugs"])) for c in cands} == {("tamoxifen",)}                    # 저위험이면 OFS 빼기
    cands, _ = _broad("ET", rows, menopausal="postmenopausal")
    assert {c["drugs"][0] for c in cands} == {"anastrozole", "letrozole", "exemestane", "tamoxifen"}
    assert _broad("ET", rows, menopausal=None) == (None, None)                                # 폐경 미상은 펼치지 않음
    assert _broad("ET", rows, disease=None) == (None, None)                                   # 병기 범주 미상은 펼치지 않음
    # 전이성은 전이성 행으로 펼친다 (2026-11-26, 아래 test_metastatic_*)


def test_broad_cht_followed_by_et_by_phase_and_history():
    """'ChT followed by ET': 선행 항암 뒤 보조 결정이면 ET, 그 밖은 ChT(허용 범주 안의 급여 행만)를 펼친다."""
    rows = [_row("ac", ["doxorubicin", "cyclophosphamide"]), _row("fac", ["fluorouracil", "doxorubicin", "cyclophosphamide"]),
            _row("cap", ["capecitabine"], ("HR+/HER2-", "TNBC")), _row("tras", ["trastuzumab"], ("HR+/HER2+",))]
    cands, note = _broad("ChT followed by ET", rows, phase="neoadjuvant")
    assert [c["drugs"] for c in cands] == [["doxorubicin", "cyclophosphamide"]] and "항암을 먼저" in note
    cands, note = _broad("ChT followed by ET", rows, phase="adjuvant", prior_chemo=True)
    assert "내분비요법" in note and all("doxorubicin" not in c["drugs"] for c in cands)


def test_broad_keeps_named_drugs_and_korean():
    """ET와 함께 적힌 약(olaparib)은 조합마다 더하고, LHRH가 적혀 있으면 OFS 요법만 쓴다. 한국어 '내분비요법'도 ET다."""
    cands, _ = _broad("olaparib + ET", [])
    assert cands and all("olaparib" in c["drugs"] for c in cands)
    cands, _ = _broad("내분비요법 (ET) + LHRH agonist", [])
    assert cands and all(len({"goserelin", "leuprolide"} & set(c["drugs"])) == 1 for c in cands)   # LHRH 약 하나씩
    cands, _ = _broad("내분비요법", [], menopausal="postmenopausal")
    assert {c["drugs"][0] for c in cands} == {"anastrozole", "letrozole", "exemestane", "tamoxifen"}


def test_narrow_or_parts_are_separate_regimens():
    """'Tamoxifen or OFS-tamoxifen or OFS-AI'는 세 요법 중 하나다. 약 네 개 병용으로 합치지 않는다 (20261118 VC-0121)."""
    from src.recommend.postprocess import _narrow_candidates
    cands = _narrow_candidates({"therapy": "Tamoxifen or OFS-tamoxifen or OFS-AI", "drugs": []}, [], {}, TODAY, None)
    drugs = {tuple(sorted(c["drugs"])) for c in cands}
    assert ("tamoxifen",) in drugs and ("goserelin", "tamoxifen") in drugs and ("leuprolide", "tamoxifen") in drugs
    assert ("anastrozole", "goserelin") in drugs and ("anastrozole", "leuprolide") in drugs   # LHRH 약 하나씩 (2026-11-26)
    assert all(len(set(d) & {"tamoxifen", "anastrozole", "letrozole", "exemestane"}) == 1 for d in drugs)


def test_one_lhrh_candidate_matches_row_listing_both_lhrh():
    """2026-11-26: LHRH 약을 조합마다 하나씩 넣은 OFS+AI 후보도 goserelin·leuprolide를 함께 적은 급여 행에 정확히 맞는다.
    (#169 뒤 조기 보조 r04~r06을 잃고 '맞는 급여 행 없음'이 되던 문제) 행에 없는 약까지 맞다고 하지는 않는다."""
    from src.recommend.postprocess import _drugs_match
    adj = _row("adj-ofs-ana", ["goserelin", "leuprolide", "anastrozole", "abemaciclib"])
    adj["reimbursement"]["stage"] = "adjuvant"
    adj["reimbursement"]["combination"] = {"added_drug": ["abemaciclib"],
                                           "base_regimen": ["goserelin", "leuprolide", "anastrozole"]}
    cands, _ = _broad("ET", [adj])
    hit = {tuple(c["drugs"]): c["reimbursement_citations"] for c in cands}
    assert hit[("goserelin", "anastrozole")] == ["adj-ofs-ana"] and hit[("leuprolide", "anastrozole")] == ["adj-ofs-ana"]
    plain = _row("pal-ofs-ana", ["goserelin", "leuprolide", "anastrozole"])
    assert _drugs_match({"drugs": ["leuprolide", "anastrozole"]}, plain, exact=True)
    assert not _drugs_match({"drugs": ["anastrozole"]}, plain, exact=True)
    assert not _drugs_match({"drugs": ["goserelin", "letrozole"]}, plain, exact=True)


# 2026-11-26 전이성 넓은 계열(ET·ChT) 펼치기 (사전의 disease=metastatic 행, ESMO MBC 2026)
MET = {"disease": "metastatic", "phase": None, "high_risk": None, "menopausal": "postmenopausal"}


def test_metastatic_et_alone_by_menopause_and_subtype():
    """ET 단독: 폐경 후 HR+/HER2-는 AI·fulvestrant, 폐경 전은 모두 OFS와 함께, HR+/HER2+는 AI만 (ESMO MBC e03e88·c0c05b·2cded5)."""
    cands, _ = _broad("ET alone", [], **MET)
    assert {tuple(c["drugs"]) for c in cands} == {("anastrozole",), ("letrozole",), ("exemestane",), ("fulvestrant",)}
    cands, _ = _broad("ET alone", [], **{**MET, "menopausal": "premenopausal"})
    assert cands and all(len({"goserelin", "leuprolide"} & set(c["drugs"])) == 1 for c in cands)
    assert {d for c in cands for d in c["drugs"]} - {"goserelin", "leuprolide"} == {"anastrozole", "letrozole", "exemestane",
                                                                                      "fulvestrant"}
    cands, _ = _broad("pertuzumab-trastuzumab-ET", [], **{**MET, "subtype": "HR+/HER2+"})
    assert {c["drugs"][0] for c in cands} == {"anastrozole", "letrozole", "exemestane"}
    assert all({"pertuzumab", "trastuzumab"} <= set(c["drugs"]) for c in cands)
    assert _broad("ET alone", [], **{**MET, "menopausal": None}) == (None, None)


def test_metastatic_cht_uses_allowed_rows_and_name_hints():
    """전이성 항암: 허용 범주 안의 급여 행만 (HR+/HER2-는 taxane·capecitabine). 'single-agent'는 약 하나짜리 행만,
    'Carboplatin-based'는 carboplatin이 든 항암 행만 (함께 쓰는 약은 항암이면 된다)."""
    rows = [_row("doc", ["docetaxel"]), _row("cap", ["capecitabine"]), _row("doc-cap", ["docetaxel", "capecitabine"]),
            _row("dox", ["doxorubicin"]), _row("ifo", ["ifosfamide"]), _row("carbo", ["carboplatin"]),
            _row("pac-carbo", ["paclitaxel", "carboplatin"]), _row("gem-carbo", ["gemcitabine", "carboplatin"]),
            _row("pac", ["paclitaxel"])]
    cands, _ = _broad("Chemotherapy", rows, **MET)
    assert {tuple(c["drugs"]) for c in cands} == {("docetaxel",), ("capecitabine",), ("docetaxel", "capecitabine"), ("paclitaxel",)}
    cands, _ = _broad("Sequential single-agent ChT", rows, **MET)
    assert {tuple(c["drugs"]) for c in cands} == {("docetaxel",), ("capecitabine",), ("paclitaxel",)}
    cands, _ = _broad("Carboplatin-based ChT", rows, **{**MET, "subtype": "TNBC", "menopausal": None})
    assert {tuple(c["drugs"]) for c in cands} == {("carboplatin",), ("paclitaxel", "carboplatin"), ("gemcitabine", "carboplatin")}


# 2026-11-26 항HER2 계열 이름 펼치기 (사전의 HER2·HER2_ET 행)
def test_early_her2_after_neoadjuvant_by_pcr():
    """수술 후 결정, 선행 항암·항HER2를 받았으면 남은 항HER2만 pCR로 펼친다 (ESMO EBC her2pos-16dd9e·c58918·ae367a).
    pCR을 모르면 펼치지 않는다. 선행 항암이 없으면 항암과 항HER2를 함께 시작하는 급여 요법으로 펼친다 (행이 없으면 없음)."""
    name = "HER2-directed therapy (with initial concurrent ChT) for 12 months"
    base = {"subtype": "HR-/HER2+", "phase": "adjuvant", "prior_chemo": True}
    cands, note = _broad(name, [], **base, pcr="no")
    assert [c["drugs"] for c in cands] == [["trastuzumab emtansine"]] and "남은 항HER2" in note
    cands, _ = _broad(name, [], **base, pcr="yes")
    assert {tuple(c["drugs"]) for c in cands} == {("trastuzumab",), ("pertuzumab", "trastuzumab")}
    assert _broad(name, [], **base, pcr=None) == (None, None)
    assert _broad(name, [], **{**base, "prior_chemo": False}, pcr="yes") == (None, None)


def test_metastatic_her2_without_cht_and_with_et():
    """전이성: ER 음성 'HER2-targeted therapy without ChT'는 pertuzumab+trastuzumab·trastuzumab (her2-1l-f39214).
    ER 양성 'ET + HER2-targeted therapy'는 AI마다 항HER2 4가지 (her2-1l-406dd2). 예를 든 괄호의 약은 고정 약이 아니다."""
    cands, _ = _broad("HER2-targeted therapy without ChT", [], **{**MET, "subtype": "HR-/HER2+", "menopausal": None})
    assert {tuple(c["drugs"]) for c in cands} == {("pertuzumab", "trastuzumab"), ("trastuzumab",)}
    rows = [_row("tra-ana", ["trastuzumab", "anastrozole"]), _row("lap-let", ["lapatinib", "letrozole"])]
    cands, _ = _broad("ET (e.g. an AI) + HER2-targeted therapy (e.g. trastuzumab)", rows, **{**MET, "subtype": "HR+/HER2+"})
    drugs = {tuple(sorted(c["drugs"])) for c in cands}
    assert len(drugs) == 12 and ("anastrozole", "trastuzumab") in drugs and ("lapatinib", "letrozole") in drugs
    hit = {tuple(sorted(c["drugs"])): c["reimbursement_citations"] for c in cands}
    assert hit[("anastrozole", "trastuzumab")] == ["tra-ana"] and hit[("lapatinib", "letrozole")] == ["lap-let"]
    assert _broad("ICI + ChT", [], **{**MET, "subtype": "TNBC"}) == (None, None)   # ICI는 아직 펼치지 않음


def _her2_row(cid, regimens, subtype=("HR+/HER2+", "HR-/HER2+")):
    r = _row(cid, sorted({d for g in regimens for d in g["drugs"] + g["optional"]}), subtype)
    r["reimbursement"]["regimens"] = regimens
    return r


def _her2_rows():   # _reg는 아래에 정의돼 있어 함수로 만든다
    return [
        _her2_row("ac-th-p", [_reg(["doxorubicin", "cyclophosphamide", "trastuzumab", "paclitaxel"], ["pertuzumab"])]),
        _her2_row("tchp", [_reg(["pertuzumab", "trastuzumab", "docetaxel", "carboplatin"])]),
        _her2_row("fec-ptd", [_reg(["fluorouracil", "epirubicin", "cyclophosphamide", "pertuzumab", "trastuzumab", "docetaxel"])]),
        _her2_row("ptd", [_reg(["pertuzumab", "trastuzumab", "docetaxel"])]),        # 조기: 뼈대가 taxane 하나뿐
        _her2_row("tc-h", [_reg(["trastuzumab", "docetaxel", "cyclophosphamide"])]),   # 조기: 두 뼈대 어디에도 없음
        _her2_row("th", [_reg(["trastuzumab", "paclitaxel"])]),                       # 전이성 1차: pertuzumab 없음
        _her2_row("h", [_reg(["trastuzumab"])]),                       # 항암 없는 행
        _her2_row("t-dm1", [_reg(["trastuzumab emtansine"])]),
        _her2_row("lap-let", [_reg(["lapatinib", "letrozole"])], ("HR+/HER2+",)),
    ]


def test_cht_her2_concurrent_class_name():
    """항암과 항HER2를 함께 시작하는 계열 이름은 이번 결정 단계 급여 행의 인정 요법 중 사전(ChT_HER2)의 ESMO 요법과 약이
    정확히 맞는 것으로 펼친다 (2026-11-30, 12-01 범위 대신 요법 모양으로. ESMO EBC her2pos 16dd9e·c8f4e5, MBC her2-1l
    8cddda). ± 약은 뺀 조합과 넣은 조합을 따로 맞춘다. 조기 뼈대는 anthracycline–taxane 또는 taxane–carboplatin이라
    PTD·TC + H·FEC → PTD는 빠지고, 전이성 1차는 taxane + pertuzumab + trastuzumab이라 TH는 빠진다.
    이름의 항HER2 약(HP, pertuzumab)은 들어야 한다."""
    early = {"subtype": "HR-/HER2+", "phase": "neoadjuvant", "prior_chemo": False}
    cands, _ = _broad("HER2-directed therapy (with initial concurrent ChT) for 12 months", _her2_rows(), **early)
    drugs = {tuple(c["drugs"]) for c in cands}
    assert drugs == {("doxorubicin", "cyclophosphamide", "trastuzumab", "paclitaxel"),
                     ("doxorubicin", "cyclophosphamide", "trastuzumab", "paclitaxel", "pertuzumab"),
                     ("pertuzumab", "trastuzumab", "docetaxel", "carboplatin")}
    assert {c["reimbursement_citations"][0] for c in cands} == {"ac-th-p", "tchp"}
    assert all(c["reimbursement"] in ("covered", "covered_conditions_unverified") for c in cands)
    cands, _ = _broad("neoadjuvant systemic ChT with anti-HER2 therapy comprising HP", _her2_rows(), **early)
    assert {c["reimbursement_citations"][0] for c in cands} == {"ac-th-p", "tchp"} and all("pertuzumab" in c["drugs"] for c in cands)
    cands, _ = _broad("adjuvant ChT combined with 1 year of anti-HER2 therapy (with pertuzumab)", _her2_rows(),
                      **{**early, "phase": "adjuvant"})
    assert len(cands) == 2 and all("pertuzumab" in c["drugs"] for c in cands)
    # 전이성 1차: taxane·vinorelbine·capecitabine + pertuzumab + trastuzumab만 (TH, carboplatin·anthracycline 든 행은 빠짐)
    cands, _ = _broad("Taxane-based ChT plus anti-HER2 therapy", _her2_rows(), **{**MET, "subtype": "HR+/HER2+"})
    assert {tuple(c["drugs"]) for c in cands} == {("pertuzumab", "trastuzumab", "docetaxel")}
    assert [c["reimbursement_citations"] for c in cands] == [["ptd"]]
    rows = [r for r in _her2_rows() if r["chunk_id"] != "ptd"]
    assert _broad("ChT + HER2-directed therapy", rows, **{**MET, "subtype": "HR-/HER2+"}) == (None, None)


def test_cht_her2_by_drug_name_hp_and_her2_subtype():
    """항HER2를 약 이름이나 HP로 적은 항암 이름, HER2 양성에서 항암만 적은 이름도 항암 + 항HER2로 펼친다 (2026-12-01.
    ESMO는 HER2 양성 항암을 늘 항HER2와 함께 권고: EBC her2pos 16dd9e·그림 6, MBC her2-1l 8cddda). 선행 항암을 받은 수술 후
    결정에서 항암만 적은 이름은 펼치지 않고, 'ChT followed by ET'는 예전처럼 ET를 펼친다. 사전 요법에 없는 항HER2 약은 펼치지 않는다."""
    neo = {"subtype": "HR-/HER2+", "phase": "neoadjuvant", "prior_chemo": False}
    cands, _ = _broad("Dual blockade with HP (versus trastuzumab alone) combined with ChT", _her2_rows(), **neo)
    assert {c["reimbursement_citations"][0] for c in cands} == {"ac-th-p", "tchp"} and all("pertuzumab" in c["drugs"] for c in cands)
    cands, _ = _broad("Trastuzumab-ChT", _her2_rows(), **{**MET, "subtype": "HR-/HER2+"})
    assert [c["drugs"] for c in cands] == [["pertuzumab", "trastuzumab", "docetaxel"]]
    assert _broad("Margetuximab-ChT", _her2_rows(), **{**MET, "subtype": "HR-/HER2+"}) == (None, None)
    backbone = "Anthracycline–taxane or taxane-carboplatin as ChT backbone"
    cands, _ = _broad(backbone, _her2_rows(), **{**neo, "subtype": "HR+/HER2+", "phase": "adjuvant"})
    assert {c["reimbursement_citations"][0] for c in cands} == {"ac-th-p", "tchp"}
    assert all({"trastuzumab"} <= set(c["drugs"]) for c in cands)          # 항암만 쓰는 조합은 없다
    post_neo = {"subtype": "HR+/HER2+", "phase": "adjuvant", "prior_chemo": True, "menopausal": "postmenopausal"}
    assert _broad(backbone, _her2_rows(), **post_neo) == (None, None)
    cands, note = _broad("ChT followed by ET", [], **post_neo)
    assert cands and "내분비요법" in note


# 2026-11-30 VH-B0006 (선행 TNBC): 계열 이름 후보 정리
TNBC_REC = {"patient_ref": "T", "subtype": "TNBC", "setting": {"disease": "early", "line": "neoadjuvant"},
            "records": [], "tests_needed": []}
ICI = {**KID1, "chunk_id": "esmo-ebc-tnbc-ici", "drugs": ["pembrolizumab"],
       "text": "TEST: stage II-III TNBC gets neoadjuvant ChT plus pembrolizumab."}
TIMING = {**KID1, "chunk_id": "esmo-ebc-tnbc-timing", "drugs": [], "text": "TEST: neoadjuvant treatment is preferred."}
ICI_ROWS = [_row("neo-pem-kn522", ["paclitaxel", "carboplatin", "doxorubicin", "cyclophosphamide", "pembrolizumab"]),
            _row("neo-ac", ["doxorubicin", "cyclophosphamide"]), _row("neo-tc", ["docetaxel", "cyclophosphamide"])]


def _tnbc(options):
    return postprocess({"options": options}, TNBC_REC, [ICI, TIMING], ICI_ROWS, TODAY, phase="neoadjuvant")


def test_gate_checks_drugs_named_in_class_option():
    """약 칸이 빈 계열 이름 후보도 이름에 적힌 약의 바이오마커를 본다 (2026-12-01 VC-0118 "ChT 6-8 주기 + olaparib").
    gBRCA를 모르면 후보를 빼고 검사 권고로, 양성이면 남긴다. 예를 든 괄호의 약은 보지 않는다."""
    ola = {**KID1, "chunk_id": "esmo-ebc-tnbc-ola", "drugs": ["olaparib"],
           "text": "TEST: gBRCA high-risk TNBC gets 1 year of adjuvant olaparib after ChT."}
    rec_in = {**TNBC_REC, "setting": {"disease": "early", "line": "adjuvant"}}
    o = lambda name: opt(therapy=name, drugs=[], rationale=f"권고된다 [{ola['chunk_id']}].",   # noqa: E731
                         citations=[ola["chunk_id"]])
    rec, log = postprocess({"options": [o("adjuvant ChT + olaparib")]}, rec_in, [ola], [], TODAY, phase="adjuvant")
    assert rec["options"] == [] and {t["test"] for t in rec["tests_needed"]} >= {"gBRCA1 검사 결과 확인"}
    positive = {**rec_in, "records": [{"marker": "gBRCA1", "status": "positive", "reason": "t"}]}
    rec, _ = postprocess({"options": [o("adjuvant ChT + olaparib")]}, positive, [ola], [], TODAY, phase="adjuvant")
    assert [x["therapy"] for x in rec["options"]] == ["adjuvant ChT + olaparib"]
    rec, _ = postprocess({"options": [o("adjuvant ChT (e.g. olaparib)")]}, rec_in, [ola], [], TODAY, phase="adjuvant")
    assert rec["tests_needed"] == []


def test_class_option_citing_no_class_or_drug_becomes_note():
    """인용 청크에 계열 이름도 약도 없으면 (치료 순서 권고) 처방 후보가 아니라 참고로 옮긴다. 지어 붙인 약도 같이 빠진다."""
    o = opt(therapy="Neoadjuvant ChT with pembrolizumab", drugs=[], rationale=f"권고된다 [{TIMING['chunk_id']}].",
            citations=[TIMING["chunk_id"]])
    rec, log = _tnbc([o])
    assert rec["options"] == []
    assert "참고 (약 후보 아님): Neoadjuvant ChT with pembrolizumab" in rec["conflicts"]


def test_class_option_with_named_drug_gets_only_rows_with_that_drug():
    """'ChT plus pembrolizumab'은 pembrolizumab이 든 급여 행만 붙인다 (항암 단독 행 AC·TC는 이 후보의 기준이 아님)."""
    o = opt(therapy="Neoadjuvant ChT plus pembrolizumab", drugs=[], rationale=f"권고된다 [{ICI['chunk_id']}].",
            citations=[ICI["chunk_id"]], reimbursement="covered_conditions_unverified")
    rec, _ = _tnbc([o])
    assert rec["options"][0]["reimbursement_citations"] == ["neo-pem-kn522"]


def test_class_option_merged_into_drug_option_with_same_advice():
    """같은 지침 청크를 약 조합으로 쓴 후보가 있으면 계열 이름 후보는 빠지고, 그 후보의 확인 문구도 지운다."""
    drug = opt(therapy="paclitaxel-carboplatin then AC with pembrolizumab",
               drugs=["paclitaxel", "carboplatin", "doxorubicin", "cyclophosphamide", "pembrolizumab"],
               rationale=f"권고된다 [{ICI['chunk_id']}].", citations=[ICI["chunk_id"]])
    cls = opt(therapy="Neoadjuvant ChT plus pembrolizumab", drugs=[], rationale=f"권고된다 [{ICI['chunk_id']}].",
              citations=[ICI["chunk_id"]])
    rec, log = _tnbc([drug, cls])
    assert [o["therapy"] for o in rec["options"]] == [drug["therapy"]]
    assert not any(c.startswith("Neoadjuvant ChT plus pembrolizumab: ") for c in rec["conflicts"])
    assert any("겹침" in line for line in log)


WITH_WITHOUT = {**KID1, "chunk_id": "esmo-ebc-tnbc-orno", "drugs": ["pembrolizumab"],
                "text": "TEST: TNBC is treated with ChT with or without an ICI (pembrolizumab)."}


def test_no_ici_alternative_added_when_only_ici_options():
    """선행 TNBC에서 주 후보가 ICI 병용뿐이고 'ChT with or without an ICI' 청크가 왔으면 ICI 없는 항암 대안을 더한다.
    약 조합은 항암 급여 행으로 펼치고 pembrolizumab 행은 쓰지 않는다."""
    drug = opt(therapy="paclitaxel-carboplatin then AC with pembrolizumab",
               drugs=["paclitaxel", "carboplatin", "doxorubicin", "cyclophosphamide", "pembrolizumab"],
               rationale=f"권고된다 [{ICI['chunk_id']}].", citations=[ICI["chunk_id"]])
    rows = ICI_ROWS + [_row("neo-ec", ["epirubicin", "cyclophosphamide"])]
    rec, log = postprocess({"options": [drug]}, TNBC_REC, [ICI, WITH_WITHOUT], rows, TODAY, phase="neoadjuvant")
    alt = rec["options"][-1]
    assert alt["therapy"].startswith("Neoadjuvant ChT (when immunotherapy")
    assert alt["citations"] == [WITH_WITHOUT["chunk_id"]]
    combos = {tuple(c["drugs"]) for c in alt["candidates"]}
    assert combos and not any("pembrolizumab" in c for c in combos)


def test_no_ici_alternative_not_added_outside_its_case():
    """수술 후 결정, ICI 없는 항암 후보가 이미 있음, 청크가 없음 -> 더하지 않는다."""
    pem = opt(therapy="paclitaxel-carboplatin then AC with pembrolizumab",
              drugs=["paclitaxel", "carboplatin", "doxorubicin", "cyclophosphamide", "pembrolizumab"],
              rationale=f"권고된다 [{ICI['chunk_id']}].", citations=[ICI["chunk_id"]])
    ac = opt(therapy="AC", drugs=["doxorubicin", "cyclophosphamide"], rationale=f"권고된다 [{WITH_WITHOUT['chunk_id']}].",
             citations=[WITH_WITHOUT["chunk_id"]])
    for options, chunks, phase in (([pem], [ICI, WITH_WITHOUT], "adjuvant"), ([pem, ac], [ICI, WITH_WITHOUT], "neoadjuvant"),
                                   ([pem], [ICI], "neoadjuvant")):
        rec, _ = postprocess({"options": options}, TNBC_REC, chunks, ICI_ROWS, TODAY, phase=phase)
        assert not any(o["therapy"].startswith("Neoadjuvant ChT (when") for o in rec["options"]), phase


# 2026-11-30 급여 행의 인정 요법(D #175 reimbursement.regimens)으로 대조하고 약별 본인부담을 단다
def _reg(drugs, optional=(), copay=None):
    return {"drugs": list(drugs), "optional": list(optional), "copay_by_drug": dict(copay or {})}


def test_regimens_decide_exact_match():
    """인정 요법이 있으면 그 칸으로만 맞춘다: 요법의 약을 모두 쓰고, 그 밖의 약은 optional 안에 있어야 한다."""
    from src.recommend.postprocess import _drugs_match
    r = _row("ofs-ana", ["goserelin", "leuprolide", "anastrozole", "abemaciclib"])
    r["reimbursement"]["regimens"] = [_reg(["goserelin", "anastrozole"], ["abemaciclib"]),
                                      _reg(["leuprolide", "anastrozole"], ["abemaciclib"])]
    match = lambda drugs: _drugs_match({"drugs": drugs}, r, exact=True)   # noqa: E731
    assert match(["goserelin", "anastrozole"]) and match(["leuprolide", "anastrozole", "abemaciclib"])
    assert not match(["anastrozole"])                                    # LHRH 빠짐
    assert not match(["goserelin", "leuprolide", "anastrozole"])        # LHRH 둘 다는 인정 요법이 아님
    assert _drugs_match({"drugs": ["anastrozole"]}, r)                   # 느슨한 대조(약이 행에 다 있음)는 그대로


def test_copay_by_drug_from_matched_regimen():
    """급여로 판정된 후보에 맞은 인정 요법의 약별 본인부담을 단다. 40장 병용 행의 추가 약제는 '(비급여)' 표시가 없으면
    '급여'가 아니라 100/100 (40장 첫머리 규칙). 맞는 행이 없거나 조건 불충족이면 달지 않는다."""
    from src.recommend.postprocess import _classify
    adj = _row("ofs-ana", ["goserelin", "leuprolide", "anastrozole", "abemaciclib"])
    adj["reimbursement"]["regimens"] = [_reg(["goserelin", "anastrozole"], ["abemaciclib"],
                                             {"goserelin": "급여", "anastrozole": "급여", "abemaciclib": "100/100"})]
    combo = _row("kn522", ["paclitaxel", "carboplatin", "pembrolizumab", "doxorubicin", "cyclophosphamide"])
    combo["reimbursement"].update(stage="combination", combination={"added_drug": ["pembrolizumab"], "added_drug_coverage": None,
                                                                     "base_regimen": []})
    combo["reimbursement"]["regimens"] = [_reg(combo["drugs"], copay={d: "급여" for d in combo["drugs"]})]
    by = {c["chunk_id"]: c for c in (adj, combo)}

    def run(drugs, checker=None):
        o = {"therapy": "x", "drugs": drugs, "reimbursement": "covered_conditions_unverified", "reimbursement_reason": "",
             "reimbursement_citations": []}
        _classify(o, by, TODAY, checker)
        return o
    o = run(["goserelin", "anastrozole", "abemaciclib"])
    assert o["reimbursement_citations"] == ["ofs-ana"]
    assert o["copay_by_drug"] == {"goserelin": "급여", "anastrozole": "급여", "abemaciclib": "100/100"}
    o = run(["paclitaxel", "carboplatin", "pembrolizumab", "doxorubicin", "cyclophosphamide"])
    assert o["copay_by_drug"]["pembrolizumab"] == "100/100" and o["copay_by_drug"]["paclitaxel"] == "급여"
    assert "copay_by_drug" not in run(["letrozole"])                                             # 맞는 행 없음
    assert "copay_by_drug" not in run(["goserelin", "anastrozole"], lambda o, rows: {"status": "not_met", "reason": "x"})


def test_half_step_of_regimen_is_not_covered():
    """약이 행에 다 있어도 인정 요법의 한 단계를 반만 쓴 후보(AC에서 doxorubicin이 빠짐)는 그 행의 급여가 아니다.
    단계를 통째로 쓴 후보(수술 후 trastuzumab + paclitaxel 단계, 받는 중인 요법에 더하는 약)는 예전처럼 그 행으로 판정한다."""
    from src.recommend.postprocess import _classify
    r22 = _row("ac-th", ["doxorubicin", "cyclophosphamide", "trastuzumab", "paclitaxel", "pertuzumab"])
    r22["reimbursement"]["regimen"] = ["AC → trastuzumab + paclitaxel ± pertuzumab"]
    r22["reimbursement"]["regimens"] = [{**_reg(["doxorubicin", "cyclophosphamide", "trastuzumab", "paclitaxel"], ["pertuzumab"]),
                                         "steps": [["doxorubicin", "cyclophosphamide"], ["trastuzumab", "paclitaxel"]]}]
    adj = _row("ana", ["anastrozole", "abemaciclib"])
    adj["reimbursement"]["regimens"] = [_reg(["anastrozole"], ["abemaciclib"])]
    by = {c["chunk_id"]: c for c in (r22, adj)}

    def run(drugs):
        o = {"therapy": "x", "drugs": drugs, "reimbursement": "covered", "reimbursement_reason": "", "reimbursement_citations": []}
        _classify(o, by, TODAY, lambda o, rows: {"status": "met", "reason": ""})
        return o
    o = run(["trastuzumab", "pertuzumab", "paclitaxel", "cyclophosphamide"])
    assert (o["reimbursement"], o["reimbursement_basis"], o["reimbursement_citations"]) == ("no_criteria", "no_matching_row", ["ac-th"])
    assert "인정 요법과 다름" in o["reimbursement_reason"] and "AC → trastuzumab" in o["reimbursement_reason"]
    assert run(["trastuzumab", "paclitaxel"])["reimbursement"] == "covered"     # 한 단계를 통째로
    assert run(["abemaciclib"])["reimbursement"] == "covered"                   # 받는 중인 내분비요법에 더하는 약


def test_copay_by_drug_for_whole_step_of_regimen():
    """단계를 통째로 쓴 후보(KEYNOTE-522 첫 단계 paclitaxel + carboplatin + pembrolizumab)도 그 요법의 약별 본인부담을 단다
    (2026-12-02 VH-B0002: r21 급여인데 carboplatin·pembrolizumab 100/100이 빠졌다). 정확히 맞는 요법이 먼저다."""
    from src.recommend.postprocess import _copay_by_drug
    drugs = ["paclitaxel", "carboplatin", "pembrolizumab", "doxorubicin", "cyclophosphamide"]
    combo = _row("kn522", drugs)
    combo["reimbursement"].update(stage="combination", combination={"added_drug": ["pembrolizumab"], "added_drug_coverage": None,
                                                                     "base_regimen": []})
    combo["reimbursement"]["regimens"] = [{**_reg(drugs, copay={"paclitaxel": "급여", "carboplatin": "100/100",
                                                                "pembrolizumab": "100/100", "doxorubicin": "급여",
                                                                "cyclophosphamide": "급여"}),
                                           "steps": [drugs[:3], ["doxorubicin", "cyclophosphamide", "pembrolizumab"]]}]
    assert _copay_by_drug({"drugs": drugs[:3]}, [combo]) == {"paclitaxel": "급여", "carboplatin": "100/100",
                                                              "pembrolizumab": "100/100"}
    assert _copay_by_drug({"drugs": ["paclitaxel", "carboplatin"]}, [combo]) is None    # 단계를 반만 씀
    exact = _row("pc", ["paclitaxel", "carboplatin", "pembrolizumab"])
    exact["reimbursement"]["regimens"] = [_reg(drugs[:3], copay={d: "급여" for d in drugs[:3]})]
    assert _copay_by_drug({"drugs": drugs[:3]}, [combo, exact])["carboplatin"] == "급여"


def test_copay_by_drug_prefers_non_combination_row():
    """40장 행(ribociclib 추가, 100/100)과 다른 장 급여 행(ribociclib + letrozole 급여)이 함께 맞으면 다른 장 행의 값."""
    from src.recommend.postprocess import _copay_by_drug
    combo = _row("combo-ribo", ["ribociclib", "letrozole"])
    combo["reimbursement"].update(stage="combination", combination={"added_drug": ["ribociclib"], "added_drug_coverage": None,
                                                                     "base_regimen": ["letrozole"]})
    combo["reimbursement"]["regimens"] = [_reg(["ribociclib", "letrozole"], copay={"ribociclib": "급여", "letrozole": "급여"})]
    endo = _row("pal-ribo", ["ribociclib", "letrozole"])
    endo["reimbursement"]["regimens"] = [_reg(["ribociclib", "letrozole"], copay={"ribociclib": "급여", "letrozole": "급여"})]
    o = {"drugs": ["ribociclib", "letrozole"]}
    assert _copay_by_drug(o, [combo]) == {"ribociclib": "100/100", "letrozole": "급여"}
    assert _copay_by_drug(o, [combo, endo]) == {"ribociclib": "급여", "letrozole": "급여"}


# 2026-11-30 run_flow 20261130 점검: HR 음성 ET 후보, PARP 계열 이름, ChT + 면역항암제
HER2_EARLY = {"patient_ref": "T", "subtype": "HR-/HER2+", "setting": {"disease": "early", "line": "neoadjuvant"},
              "records": [], "tests_needed": []}
ET_NOTE = {**KID1, "chunk_id": "esmo-ebc-her2-et", "drugs": [],
           "text": "TEST: anti-HER2 administration can be combined, if indicated, with RT and ET."}


def test_endocrine_only_class_option_dropped_for_hr_negative():
    """HR 음성 환자에게 ET만 가리키는 계열 이름 후보는 참고로 옮긴다. HR 양성 환자에게는 남긴다 (VC-0144)."""
    o = opt(therapy="Administration can be combined—if indicated—with RT and ET", drugs=[],
            rationale=f"권고된다 [{ET_NOTE['chunk_id']}].", citations=[ET_NOTE["chunk_id"]])
    rec, log = postprocess({"options": [o]}, HER2_EARLY, [ET_NOTE], [], TODAY, phase="neoadjuvant")
    assert rec["options"] == []
    assert any(c.startswith("참고 (HR 음성이라 내분비요법 해당 없음)") for c in rec["conflicts"])
    rec, _ = postprocess({"options": [o]}, {**HER2_EARLY, "subtype": "HR+/HER2+"}, [ET_NOTE], [], TODAY, phase="neoadjuvant")
    assert [x["therapy"] for x in rec["options"]] == [o["therapy"]]


def test_endocrine_only_check_keeps_mixed_names():
    """ET와 다른 치료가 함께 적힌 이름은 내분비요법만이 아니다."""
    from src.recommend.postprocess import _endocrine_only
    assert _endocrine_only("ET alone") and _endocrine_only("OFS + tamoxifen") and _endocrine_only("AI")
    assert not _endocrine_only("ET + HER2-targeted therapy") and not _endocrine_only("ChT followed by ET")
    assert not _endocrine_only("AI—ribociclib") and not _endocrine_only("ET + CDK4/6 inhibitor")


def test_parp_class_name_expands_to_chunk_drugs():
    """'PARP 억제제 단독 요법'은 공용 사전 PARP_inhibitor 약 중 인용 청크에 있는 약으로 펼친다 (VC-0140)."""
    rec_br = {"patient_ref": "T", "subtype": "HR+/HER2-", "setting": {"disease": "metastatic", "line": "2L"},
              "records": [], "tests_needed": []}
    parp = {**KID1, "chunk_id": "esmo-mbc-parp", "drugs": ["olaparib", "talazoparib"], "text": "TEST: PARPi for gBRCA."}
    o = opt(therapy="PARP 억제제 단독 요법", drugs=[], rationale=f"권고된다 [{parp['chunk_id']}].", citations=[parp["chunk_id"]])
    rows = [_row("ola", ["olaparib"]), _row("tala", ["talazoparib"])]
    rec, _ = postprocess({"options": [o]}, rec_br, [parp], rows, TODAY)
    assert {tuple(c["drugs"]) for c in rec["options"][0]["candidates"]} == {("olaparib",), ("talazoparib",)}


def test_cht_with_named_ici_uses_rows_with_that_drug():
    """'Pembrolizumab—ChT (paclitaxel, nab-paclitaxel or carboplatin—gemcitabine)'는 pembrolizumab이 든 행만, 항암은 이름의
    약으로 (사전 범위 밖 gemcitabine 포함). 항암 단독 행은 쓰지 않는다 (VC-0104·0136)."""
    rows = [_row("pem-pac", ["pembrolizumab", "paclitaxel"]), _row("pem-gem-carbo", ["pembrolizumab", "gemcitabine", "carboplatin"]),
            _row("pac", ["paclitaxel"]), _row("pem-eri", ["pembrolizumab", "eribulin"])]
    cands, _ = _broad("Pembrolizumab—ChT (paclitaxel, nab-paclitaxel or carboplatin—gemcitabine)", rows,
                      **{**MET, "subtype": "TNBC", "menopausal": None})
    assert {tuple(c["drugs"]) for c in cands} == {("pembrolizumab", "paclitaxel"), ("pembrolizumab", "gemcitabine", "carboplatin")}
    # 이름에 항암 약이 없으면 사전 범위(전이성 TNBC 항암)로. 같은 세부 계열 약이 둘 든 행('AC 또는 EC'를 한 행에 적은
    # 병용 행)은 한 조합으로 쓰지 않는다
    rows.append(_row("pem-ac-ec", ["pembrolizumab", "doxorubicin", "epirubicin", "cyclophosphamide"]))
    cands, _ = _broad("ChT plus pembrolizumab", rows, **{**MET, "subtype": "TNBC", "menopausal": None})
    assert {tuple(c["drugs"]) for c in cands} == {("pembrolizumab", "paclitaxel"), ("pembrolizumab", "eribulin")}


def test_expanded_class_option_still_merged_into_same_advice():
    """ChT + 면역항암제 후보가 펼쳐져도, 같은 청크를 약으로 쓴 후보가 있으면 하나로 합친다 (VH-B0006)."""
    drug = opt(therapy="paclitaxel-carboplatin then AC with pembrolizumab",
               drugs=["paclitaxel", "carboplatin", "doxorubicin", "cyclophosphamide", "pembrolizumab"],
               rationale=f"권고된다 [{ICI['chunk_id']}].", citations=[ICI["chunk_id"]])
    cls = opt(therapy="Neoadjuvant ChT plus pembrolizumab", drugs=[], rationale=f"권고된다 [{ICI['chunk_id']}].",
              citations=[ICI["chunk_id"]])
    for options in ([drug, cls], [cls, drug]):
        rec, _ = _tnbc(options)
        assert [o["therapy"] for o in rec["options"]] == [drug["therapy"]]


# 2026-11-30 급여 기준 원문 확인 (A): 40장 '공고 범위 제외' 행, 선행요법 뒤 수술 후 항HER2
HER2_ADJ = {"patient_ref": "T", "subtype": "HR+/HER2+", "setting": {"disease": "early", "line": "adjuvant"},
            "records": [{"marker": "HER2", "status": "positive"}], "tests_needed": []}
HP_CHUNK = {**KID1, "chunk_id": "esmo-ebc-her2-hp", "drugs": ["trastuzumab", "pertuzumab", "docetaxel", "carboplatin"],
            "text": "TEST: docetaxel-carboplatin-trastuzumab-pertuzumab, then complete 1 year of trastuzumab-pertuzumab."}


def test_combo_row_out_of_notice_scope_not_used():
    """40장 병용 행의 비고가 '공고 범위 제외'면 시행 중인 행이 아니다. 같은 약의 9장 행으로만 판정한다 (VC-0136)."""
    from src.recommend.postprocess import _valid_reimb
    combo = _row("combo-pem-pac", ["pembrolizumab", "paclitaxel"])
    combo["reimbursement"].update(stage="combination", conditions={"human_review": ["공고 범위 제외"]})
    kept = _row("combo-kn522", ["pembrolizumab", "paclitaxel"])
    kept["reimbursement"].update(stage="combination", conditions={"human_review": []})
    assert not _valid_reimb(combo, TODAY) and _valid_reimb(kept, TODAY) and _valid_reimb(_row("pal-r06", ["x"]), TODAY)


def _neo_rows():
    neo = _row("neo-tchp", ["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"])
    neo["reimbursement"].update(stage="neoadjuvant", conditions={"notes": [
        "허가사항에 따라 수술후보조요법으로 trastuzumab 단독요법 또는 trastuzumab과 pertuzumab 병용요법을 시행함."]})
    other = _row("neo-thp-fec", ["docetaxel", "trastuzumab", "pertuzumab"])
    other["reimbursement"].update(stage="neoadjuvant", conditions={"notes": [
        "허가사항에 따라 수술후보조요법으로 'FEC + trastuzumab' 요법을 시행함"]})
    adj = _row("adj-hp", ["trastuzumab", "pertuzumab"])
    adj["reimbursement"].update(stage="adjuvant")
    adj_tchp = _row("adj-tchp", ["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"])
    adj_tchp["reimbursement"].update(stage="adjuvant")
    return [neo, other, adj, adj_tchp]


def test_out_of_notice_only_from_human_review():
    """#188(D): combo-r24는 human_review에 '공고 범위 제외'(행 전체 제외), combo-r25는 같은 원문을 notes에 옮겼다
    ('(※)에 의해 투여한 환자에 한하여' 제외라 실제 2차 이상에는 남음). B는 human_review만 보고 행을 뺀다."""
    from src.recommend.postprocess import _valid_reimb
    r24 = _row("combo-r24", ["pembrolizumab", "paclitaxel"])
    r24["reimbursement"].update(stage="combination", conditions={"human_review": ["공고 범위 제외"], "notes": []})
    r25 = _row("combo-r25", ["pembrolizumab", "gemcitabine", "carboplatin"])
    r25["reimbursement"].update(stage="combination", conditions={"human_review": [], "notes": [
        "단, (※)에 의해 투여한 환자에 한하여 적용됨", "공고 범위 제외"]})
    assert not _valid_reimb(r24, TODAY) and _valid_reimb(r25, TODAY)


def _phased_neo_rows():
    """D #184 형식: 선행 HER2 행에 수술 전(phase neoadjuvant)·수술 후(phase adjuvant) 인정 요법이 따로 있다."""
    tchp = _row("neo-tchp-p", ["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"])
    tchp["reimbursement"].update(stage="neoadjuvant", regimens=[
        {**_reg(["pertuzumab", "trastuzumab", "docetaxel", "carboplatin"], copay={"pertuzumab": "30/100"}), "phase": "neoadjuvant"},
        {**_reg(["trastuzumab"]), "phase": "adjuvant"},
        {**_reg(["trastuzumab", "pertuzumab"], copay={"pertuzumab": "100/100"}), "phase": "adjuvant"}])
    ptd = _row("neo-ptd-p", ["docetaxel", "trastuzumab", "pertuzumab", "fluorouracil", "epirubicin", "cyclophosphamide"])
    ptd["reimbursement"].update(stage="neoadjuvant", regimens=[
        {**_reg(["pertuzumab", "trastuzumab", "docetaxel"], copay={"pertuzumab": "30/100"}), "phase": "neoadjuvant"},
        {**_reg(["fluorouracil", "epirubicin", "cyclophosphamide", "trastuzumab"]), "phase": "adjuvant"},
        {**_reg(["fluorouracil", "epirubicin", "cyclophosphamide", "trastuzumab", "pertuzumab"],
                copay={"pertuzumab": "100/100"}), "phase": "adjuvant"}])
    return [tchp, ptd]


def test_regimen_phase_follows_decision_phase():
    """인정 요법에 단계(phase)가 있으면 이번 결정 단계의 항목만 맞춘다 (D #184, 2026-12-01). 수술 전 결정에서 trastuzumab
    단독은 선행 행의 수술 후 항목과 맞지 않고, 같은 pertuzumab도 수술 전 30/100, 수술 후 100/100으로 나온다.
    선행 뒤 수술 후 판정은 받은 선행 행의 수술 후 요법으로만 한다 (PTD를 받았으면 FEC + trastuzumab ± pertuzumab)."""
    from src.recommend import postprocess as P
    met = lambda o, rows: {"status": "met", "reason": ""}   # noqa: E731
    rows = {r["chunk_id"]: r for r in _phased_neo_rows()}

    def classify(drugs, phase, neo_drugs=None):
        P._PHASE.set(phase)
        P._POST_NEO.set({"neo_drugs": set(neo_drugs), "pcr": "yes"} if neo_drugs else None)
        o = {"therapy": "x", "drugs": drugs, "reimbursement": "covered", "reimbursement_reason": "", "reimbursement_citations": []}
        try:
            P._classify(o, rows, TODAY, met)
        finally:
            P._PHASE.set(None)
            P._POST_NEO.set(None)
        return o
    P._PHASE.set("neoadjuvant")
    assert P._regimen_for({"drugs": ["trastuzumab"]}, rows["neo-tchp-p"])[0] is None
    P._PHASE.set(None)
    o = classify(["pertuzumab", "trastuzumab", "docetaxel", "carboplatin"], "neoadjuvant")
    assert o["copay_by_drug"]["pertuzumab"] == "30/100"
    tchp = ["pertuzumab", "trastuzumab", "docetaxel", "carboplatin"]
    o = classify(["trastuzumab", "pertuzumab"], "adjuvant", tchp)
    assert (o["reimbursement"], o["reimbursement_citations"], o["copay_by_drug"]["pertuzumab"]) == ("covered", ["neo-tchp-p"], "100/100")
    ptd = ["pertuzumab", "trastuzumab", "docetaxel"]
    o = classify(["fluorouracil", "epirubicin", "cyclophosphamide", "trastuzumab", "pertuzumab"], "adjuvant", ptd)
    assert (o["reimbursement"], o["reimbursement_citations"]) == ("covered", ["neo-ptd-p"])
    o = classify(["trastuzumab", "pertuzumab"], "adjuvant", ptd)   # 받지 않은 TCHP 행으로 느슨하게 맞추지 않는다
    assert (o["reimbursement"], o["reimbursement_citations"]) == ("no_criteria", [])


def test_copay_value_outside_schema_goes_to_reason():
    """recommendation.json 값 목록에 없는 본인부담(D #184 combo-r21의 '확인 필요')은 약별 칸에서 빼고 이유에 적는다."""
    import json
    from pathlib import Path
    from src.recommend.postprocess import COPAY_VALUES, _classify
    schema = json.loads(Path("schemas/recommendation.json").read_text(encoding="utf-8"))
    assert set(schema["$defs"]["copay_by_drug"]["additionalProperties"]["enum"]) == COPAY_VALUES
    r = _row("combo-kn522", ["paclitaxel", "carboplatin", "pembrolizumab"])
    r["reimbursement"].update(regimens=[_reg(["paclitaxel", "carboplatin", "pembrolizumab"],
                                             copay={"carboplatin": "확인 필요", "pembrolizumab": "100/100"})])
    o = {"therapy": "x", "drugs": ["paclitaxel", "carboplatin", "pembrolizumab"], "reimbursement": "covered",
         "reimbursement_reason": "", "reimbursement_citations": []}
    _classify(o, {r["chunk_id"]: r}, TODAY, lambda o, rows: {"status": "met", "reason": ""})
    assert o["copay_by_drug"] == {"paclitaxel": "급여", "pembrolizumab": "100/100"}
    assert "본인부담 확인 필요: carboplatin" in o["reimbursement_reason"]


def test_post_neoadjuvant_her2_uses_received_neoadjuvant_row():
    """선행 TCHP를 받은 환자의 수술 후 trastuzumab ± pertuzumab은 받은 선행 행으로 판정한다. 수술후보조 행(수술을 먼저 한
    환자의 요법)과 비고에 다른 수술 후 요법을 적은 선행 행은 쓰지 않는다. pCR이 아니면 조건 확인 필요 (VC-0120)."""
    met = lambda o, rows: {"status": "met", "reason": f"조건 충족 ({', '.join(c['chunk_id'] for c in rows)})"}   # noqa: E731

    def run(drugs, pcr="yes", neo=("docetaxel", "carboplatin", "trastuzumab", "pertuzumab")):
        o = opt(therapy=" + ".join(drugs), drugs=list(drugs), rationale="권고된다 [esmo-ebc-her2-hp].",
                citations=["esmo-ebc-her2-hp"])
        rec, _ = postprocess({"options": [o]}, HER2_ADJ, [HP_CHUNK], _neo_rows(), TODAY, met, phase="adjuvant",
                             pcr=pcr, neo_drugs=list(neo))
        return rec["options"][0]
    o = run(["trastuzumab", "pertuzumab"])
    assert (o["reimbursement"], o["reimbursement_citations"]) == ("covered", ["neo-tchp"])
    assert run(["trastuzumab"])["reimbursement_citations"] == ["neo-tchp"]
    o = run(["trastuzumab", "pertuzumab"], pcr="no")
    assert o["reimbursement"] == "covered_conditions_unverified" and "선행화학요법에 효과가 있는 경우" in o["reimbursement_reason"]
    # 선행요법 없이 수술한 환자는 수술후보조 행 그대로
    rec, _ = postprocess({"options": [opt(therapy="HP", drugs=["trastuzumab", "pertuzumab"], rationale="권고된다 [esmo-ebc-her2-hp].",
                                          citations=["esmo-ebc-her2-hp"])]},
                         HER2_ADJ, [HP_CHUNK], _neo_rows(), TODAY, met, phase="adjuvant")
    assert rec["options"][0]["reimbursement_citations"] == ["adj-hp"]
    # TCHP를 다시 주는 후보는 받은 항암(docetaxel·carboplatin)을 빼고 HP만 남겨 받은 선행 행으로 판정한다 (VC-0105·0120,
    # 재투여 규칙 2026-12-07. 그 전에는 선행 행으로도, 수술후보조 항HER2 행으로도 급여가 되지 않는 TCHP로 남았다)
    o = run(["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"])
    assert (o["drugs"], o["reimbursement"], o["reimbursement_citations"]) == (["trastuzumab", "pertuzumab"], "covered", ["neo-tchp"])
    # 선행요법 없이 수술한 환자는 수술후보조 TCHP 행 그대로 (이 환자에게는 선행 행이 검색되지 않는다)
    rec, _ = postprocess({"options": [opt(therapy="TCHP", drugs=["docetaxel", "carboplatin", "trastuzumab", "pertuzumab"],
                                          rationale="권고된다 [esmo-ebc-her2-hp].", citations=["esmo-ebc-her2-hp"])]},
                         HER2_ADJ, [HP_CHUNK], _neo_rows()[2:], TODAY, met, phase="adjuvant")
    assert rec["options"][0]["reimbursement_citations"] == ["adj-tchp"]

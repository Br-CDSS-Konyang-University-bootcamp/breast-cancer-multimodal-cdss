# tests/rag/test_stage_leaf.py
# 수술 먼저 한 보조 결정: ESMO 그림 6·7 수술 뒤 잎을 병리 병기(stage.pt·stage.pn)로 고르기 (src/rag/stage_leaf.py, B #222)
import json
from pathlib import Path

import pytest

from src.rag.chunk_store import get_chunk, load_guideline_chunks
from src.rag.retrieve import _with_stage_leaves, from_confirmed_state
from src.rag.stage_leaf import matching_leaves, stage_check

BASE_DIR = Path(__file__).resolve().parents[2]
P = "esmo-ebc-2024-02-"
FIG7 = {"pT1a": P + "fig7-5ab655", "pT1b": P + "fig7-8ccb0b", ">pT1b": P + "fig7-304a0f"}
FIG6 = {"pT1 pN0": P + "fig6-207157", ">=pT2 pN0": P + "fig6-f25e5f", "pN+": P + "fig6-549ca3"}


def _ids(subtype, pt, pn):
    return {c["chunk_id"] for c in matching_leaves(load_guideline_chunks(), subtype, pt, pn)}


@pytest.mark.parametrize("pt,pn,expected", [
    ("T1a", "negative", {FIG7["pT1a"]}),
    ("T1b", "negative", {FIG7["pT1b"]}),
    ("T1c", "negative", {FIG7[">pT1b"]}),
    ("T2", "negative", {FIG7[">pT1b"]}),
    ("T1b", "positive", {FIG7[">pT1b"]}),  # '>pT1b any pN'은 형제 잎을 뺀 나머지: 림프절 양성이면 이 잎
    ("T1", "negative", set()),              # 하위 글자가 없으면 가를 수 없어 넣지 않는다
])
def test_tnbc_leaf_by_stage(pt, pn, expected):
    assert _ids("TNBC", pt, pn) == expected


@pytest.mark.parametrize("subtype", ["HR+/HER2+", "HR-/HER2+"])
@pytest.mark.parametrize("pt,pn,expected", [
    ("T1c", "negative", {FIG6["pT1 pN0"]}),
    ("T1", "negative", {FIG6["pT1 pN0"]}),
    ("T2", "negative", {FIG6[">=pT2 pN0"]}),
    ("T1c", "positive", {FIG6["pN+"]}),
    ("T3", "positive", {FIG6["pN+"]}),
    ("T2", None, set()),                    # 림프절을 모르면 가를 수 없다
])
def test_her2_leaf_by_stage(subtype, pt, pn, expected):
    assert _ids(subtype, pt, pn) == expected


def test_off_stage_leaves_are_wrong_and_unknown_is_kept():
    text = lambda cid: get_chunk(cid)["text"]
    assert stage_check(text(FIG7["pT1a"]), "T2", "negative") is False
    assert stage_check(text(FIG7["pT1b"]), "T1c", "negative") is False
    assert stage_check(text(FIG6["pT1 pN0"]), "T1c", "positive") is False
    assert stage_check(text(FIG7["pT1a"]), "T1", "negative") is None   # 하위 글자 없음
    assert stage_check(text(FIG7["pT1a"]), None, None) is None
    # 선행 뒤 경로('cN+ or pN+ at initial diagnosis')와 병리 조건이 없는 경로는 보지 않는다
    assert stage_check(text(P + "fig6-163f7d"), "T2", "negative") is None
    assert stage_check(text(P + "fig4-08ac92"), "T2", "negative") is None


def test_with_stage_leaves_drops_off_stage_and_adds_matching_leaf_first():
    rec = {"chunk_id": P + "tnbc-725b0b", "chunk_kind": "recommendation", "text": "TNBC ChT", "score": 3.0}
    wrong = {**get_chunk(FIG7["pT1a"]), "score": 2.0}
    other = {**get_chunk(P + "fig4-08ac92"), "score": 1.5}
    out = _with_stage_leaves([rec, wrong, other], "TNBC", "T2", "negative")
    assert [c["chunk_id"] for c in out] == [rec["chunk_id"], FIG7[">pT1b"], other["chunk_id"]]
    leaf = out[1]
    assert leaf["matched_by"] == "pathologic_stage" and leaf["score"] == 1.5 and leaf["parent"]
    # 이미 검색된 맞는 잎은 그 자리 그대로 (두 번 넣지 않는다)
    found = {**get_chunk(FIG7[">pT1b"]), "score": 2.5}
    assert [c["chunk_id"] for c in _with_stage_leaves([rec, found], "TNBC", "T2", "negative")] == [rec["chunk_id"],
                                                                                               FIG7[">pT1b"]]


def _state(phase, pt, pn, regimens=()):
    return {"decision_context": {}, "items": {
        "subtype": {"confirmed": "TNBC"}, "setting.disease": {"confirmed": "early"},
        "setting.phase": {"confirmed": phase}, "stage.pt": {"confirmed": pt}, "stage.pn": {"confirmed": pn},
        "prior_regimens": {"confirmed": list(regimens)}}}


def test_pathologic_stage_only_for_upfront_surgery_adjuvant():
    assert from_confirmed_state(_state("adjuvant", "T2", "negative"))[1]["pathologic_stage"] == ("T2", "negative")
    neo = [{"setting": "neoadjuvant", "drugs": ["paclitaxel"], "subclasses": ["taxane"]}]
    assert from_confirmed_state(_state("adjuvant", "T2", "negative", neo))[1]["pathologic_stage"] is None  # 선행 뒤는 ypT
    assert from_confirmed_state(_state("neoadjuvant", "T2", "negative"))[1]["pathologic_stage"] is None
    assert from_confirmed_state(_state("adjuvant", "not_assessed", "not_assessed"))[1]["pathologic_stage"] is None


def _answer_files():
    roots = [BASE_DIR / "tests" / "fixtures" / "virtual_charts", BASE_DIR / "data" / "virtual_hospital" / "tcga" / "charts"]
    for root in roots:
        for g in sorted(root.glob("**/expected/guideline.json")):
            c = g.with_name("confirmed_state.json")
            if c.exists():
                yield g, c


def test_stage_rule_never_penalizes_an_answer_and_added_leaf_is_answer():
    # 규칙 추가 기준 (rule_review_2026-11-10.md §5): VC 정답 파일과 TCGA ① ESMO 경로 답지(#221, C 검수)의 정답 청크·그림 경로를
    # 깎지 않는다. 넣는 잎은 그 환자의 정답 그림 경로이고, 오답 목록에는 없다
    checked = added = 0
    for g, c in _answer_files():
        record, patient, _ = from_confirmed_state(json.loads(c.read_text(encoding="utf-8")))
        stage = patient.get("pathologic_stage")
        if not stage:
            continue
        answer = json.loads(g.read_text(encoding="utf-8"))
        expected = (answer.get("expected_chunks") or []) + (answer.get("expected_algorithm") or [])
        checked += 1
        for cid in expected:
            chunk = get_chunk(cid)
            assert not chunk or stage_check(chunk["text"], *stage) is not False, (g, cid, stage)
        leaves = {x["chunk_id"] for x in matching_leaves(load_guideline_chunks(), record["subtype"], *stage)}
        if leaves:
            added += 1
            assert leaves & set(expected) and not leaves & set(answer.get("not_expected") or []), (g, leaves)
    assert checked >= 4 and added >= 1  # VC만 있어도 VC-0118 (TNBC pT1b pN0 → 8ccb0b)

"""그림 경로 잎의 병리 조건(pT/pN)이 환자와 다르면 질문지에서 뺀다 (2026-12-10, src/recommend/stage_leaf.py). C의 tests/rag/test_stage_leaf.py와 이름이 겹치지 않게 test_recommend_ 를 붙였다.
청크 글은 모두 지어낸 테스트 문장이다 (지침 원문을 옮기지 않는다).
team_project 폴더에서 python -m pytest tests/recommend/test_recommend_stage_leaf.py
"""
from src.recommend.stage_leaf import drop_off_stage_leaves, off_stage


def leaf(cid, cond):
    return {"chunk_id": cid, "text": f"TEST FIGURE (algorithm path): Early X → small tumour → Surgery → {cond} → treat Footnotes: none"}


SMALL_A, SMALL_B, REST = leaf("x-fig7-a", "pT1a pN0"), leaf("x-fig7-b", "pT1b pN0"), leaf("x-fig7-rest", ">pT1b any pN")
T1_N0, T2_N0, NODE_POS = leaf("x-fig6-t1", "pT1 pN0"), leaf("x-fig6-t2", "≥pT2 pN0"), leaf("x-fig6-npos", "pN+")
TEXT = {"chunk_id": "body", "text": "TEST BODY: treat with ChT."}


def state(t, n):
    return {"fields": {"stage": {"ptnm": {"status": "present", "value": {"t": t, "n": n}}}}}


def kept(chunks, t, n, phase="adjuvant", neo=()):
    return [c["chunk_id"].replace("x-fig7-", "").replace("x-fig6-", "") for c in drop_off_stage_leaves(chunks, state(t, n), phase, list(neo))[0]]


def test_surgery_first_tnbc_keeps_only_matching_leaf():
    chunks = [SMALL_A, SMALL_B, REST, TEXT]
    assert kept(chunks, "T2", "N1") == ["rest", "body"]
    assert kept(chunks, "T1b", "N0") == ["b", "body"]
    assert kept(chunks, "T1a", "N0") == ["a", "body"]
    assert kept(chunks, "T1b", "N1") == ["rest", "body"]       # 림프절 양성은 '>pT1b any pN' 잎


def test_unknown_or_missing_letter_keeps_leaf():
    assert kept([SMALL_A, SMALL_B, REST], "T1", "N0") == ["a", "b", "rest"]   # pT1 하위 글자 없음
    assert off_stage(SMALL_A, None, None) is None


def test_her2_style_leaves_are_judged_but_figure_6_is_not_filtered():
    assert off_stage(T1_N0, "T3", "N0") and off_stage(T2_N0, "T1c", "N0") and off_stage(NODE_POS, "T1c", "N0")
    assert off_stage(T1_N0, "T1c", "N0") is None
    # 그림 6은 빼지 않는다: pT1 pN0의 맞는 잎이 검색되지 않으면 LLM 답이 나빠졌다 (2026-12-10)
    assert kept([T1_N0, T2_N0, NODE_POS], "T1c", "N0") == ["t1", "t2", "npos"]


def test_not_applied_after_neoadjuvant_or_outside_adjuvant():
    chunks = [SMALL_A, SMALL_B, REST]
    assert kept(chunks, "T2", "N1", neo=["paclitaxel"]) == ["a", "b", "rest"]
    assert kept(chunks, "T2", "N1", phase="neoadjuvant") == ["a", "b", "rest"]


def test_or_segments_and_ypt_are_not_read():
    assert off_stage(leaf("x", "cN+ or pN+ at diagnosis"), "T2", "N0") is None
    assert off_stage(leaf("y", "ypT1 ypN0"), "T3", "N1") is None

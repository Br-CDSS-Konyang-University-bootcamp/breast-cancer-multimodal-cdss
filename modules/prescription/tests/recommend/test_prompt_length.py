# tests/recommend/test_prompt_length.py
# 질문지 길이 (A 전달 src/input/handoff_recommend_prompt_to_B_2026-11-02.md): 소단원 반복 제거, 길이 제한, 빈 drugs·evidence 채우기.
# 청크 글은 모두 지어낸 테스트 문장이다 (지침·공고 원문을 옮기지 않는다).
import copy
import json

from src.recommend.llm_link import make_llm
from src.recommend.pipeline import recommend_state
from src.recommend.prompt import build_prompt, estimate_tokens, fit_prompt
from tests.recommend.test_recommend import GUIDE, INDEX_STATUS, REIMB, TODAY, bm, opt


def _with_parents():
    guide = copy.deepcopy(GUIDE)
    for g in guide:
        g["parent"] = {"chunk_id": "g-parent", "text": "지어낸 지침 소단원 시작. " + "본문 " * 20}
    reimb = copy.deepcopy(REIMB)
    for r in reimb:
        r["parent"] = {"chunk_id": "r-parent", "text": "지어낸 급여 소단원 본문 " * 50}
    return guide, reimb


def test_parent_text_once_and_no_reimbursement_parent():
    guide, reimb = _with_parents()
    text = build_prompt({}, bm(PIK3CA="positive"), guide, reimb)
    assert text.count("지어낸 지침 소단원 시작.") == 1           # 지침 소단원은 한 번만
    assert "지어낸 급여 소단원" not in text                             # 급여 소단원 본문은 넣지 않음
    assert text.count("소단원 [r-parent]") == 3 and text.count("소단원 [g-parent]") == 2   # ID는 남김


def test_estimate_tokens():
    assert estimate_tokens("가나다") == 6   # 한글 2토큰 (2026-12-07 실측 1.7)
    assert estimate_tokens("abcdef") == 2 and estimate_tokens("a" * 33) == 10


def test_fit_prompt_drops_reimbursement_first_then_guideline():
    record = bm(PIK3CA="positive")
    full, g, r, log = fit_prompt({}, record, GUIDE, REIMB)
    assert (g, r, log) == (GUIDE, REIMB, [])
    size = estimate_tokens(full)
    _, g, r, log = fit_prompt({}, record, GUIDE, REIMB, budget=size + 256 - 1)
    assert g == GUIDE and len(r) == 2 and r[-1]["chunk_id"] == "r-pre" and "r-off" in log[0]
    _, g, r, log = fit_prompt({}, record, GUIDE, REIMB, budget=600)
    assert [c["chunk_id"] for c in g] == ["g-capi"] and r == []          # 지침 청크는 1개 남김
    assert log[-1].startswith("경고")


def test_pipeline_uses_budget_and_trimmed_chunks():
    seen = {}

    def llm(prompt):
        seen["prompt"] = prompt
        return {"options": [opt(reimbursement_citations=["r-off"])], "tests_needed": [], "out_of_scope": False,
                "conflicts": []}
    llm.prompt_budget = estimate_tokens(build_prompt({}, bm(PIK3CA="positive"), GUIDE, REIMB)) + 256 - 1
    rec, log, errors = recommend_state({}, bm(PIK3CA="positive"), GUIDE, REIMB, llm, INDEX_STATUS, "fake-local", TODAY)
    assert errors == [] and "[r-off]" not in seen["prompt"]
    assert any("청크 1개 뺌" in m for m in log)
    # 질문지에서 빠진 급여 청크도 후처리에는 넘긴다 (약이 맞는 행을 규칙으로 붙이도록, D 확인 VC-0101).
    # r-off는 olaparib 행이라 이 후보와 약이 달라 붙지 않고, 약이 맞는 r-fulv가 붙는다
    assert not any("받지 않은 청크 ID" in m for m in log)
    assert rec["options"][0]["reimbursement_citations"] == ["r-fulv"]


def test_make_llm_sets_budget():
    from llm import LLMConfig
    cfg = LLMConfig(provider="ollama", model="qwen3:14b", patient_data=True, num_ctx=16384, max_tokens=4096)
    assert make_llm(config=cfg, complete=lambda *a: {}).prompt_budget == 12288


def test_fill_empty_drugs_and_evidence():
    answer = json.dumps({"options": [opt(drugs=[], evidence="")], "tests_needed": [], "out_of_scope": False,
                         "conflicts": []})
    rec, log, errors = recommend_state({}, bm(PIK3CA="positive"), GUIDE, REIMB, lambda p: answer, INDEX_STATUS, "x", TODAY)
    o = rec["options"][0]
    assert errors == [] and o["drugs"] == ["fulvestrant", "capivasertib"] and o["evidence"] == "LoE I, GoR A"
    assert any("빈 칸을" in m for m in log)


def test_dropped_reimbursement_row_still_attached():
    """D 확인 (2026-11-04, VC-0101): 질문지 길이 제한으로 빠진 급여 행도 약이 맞으면 5번 규칙으로 붙는다."""
    def llm(prompt):
        return {"options": [opt(reimbursement_citations=[])], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    # 급여 청크를 모두 뺄 만큼 작은 길이 제한 (지침 청크는 1개 남김)
    llm.prompt_budget = estimate_tokens(build_prompt({}, bm(PIK3CA="positive"), GUIDE[:1], [])) + 256
    rec, log, errors = recommend_state({}, bm(PIK3CA="positive"), GUIDE, REIMB, llm, INDEX_STATUS, "fake-local", TODAY)
    assert errors == [] and any("뺌" in m and "r-fulv" in m for m in log)
    assert rec["options"][0]["reimbursement_citations"] == ["r-fulv"]


def test_merged_cell_copies_shortened_in_prompt():
    """D #184가 40장 아래 행 청크에 옮겨 적은 병합 칸 글은 질문지에서 한 번만 넣는다 (D #188, VC-0106 질문지 길이).
    원래 행이 질문지에 있으면 옮겨 적은 글은 '같음'으로, 없으면 처음 한 번은 그대로 둔다. 청크는 바꾸지 않는다."""
    from src.recommend.prompt import _dedupe_merged
    lic = "이 약은 재발 위험이 높은 2기 및 3기 조기 유방암 환자에서 보조요법으로서 아로마타제 억제제와 병용한다."
    row = lambda n, extra="": {"chunk_id": f"hira-booklet-x-combo-r{n}", "text": f"연번 {n}\nribociclib{extra}"}   # noqa: E731
    r26 = row(26, f"\n{lic}")
    r27 = row(27, f"\n(허가사항 칸 병합, 연번 26 글)\n{lic}")
    r29 = row(29, f"\n(허가사항 칸 병합, 연번 26 글)\n{lic}\n(급여기준 칸 병합, 연번 28 글)\n폐경 전 유방암")
    short = _dedupe_merged([r26, r27, r29])
    assert short[r26["chunk_id"]] == r26["text"]
    assert lic not in short[r27["chunk_id"]] and "(허가사항 칸 병합: 연번 26 글과 같음)" in short[r27["chunk_id"]]
    assert short[r29["chunk_id"]].endswith("(허가사항 칸 병합: 연번 26 글과 같음)\n(급여기준 칸 병합, 연번 28 글)\n폐경 전 유방암")
    short = _dedupe_merged([r27, r29])                              # 원래 행(26)이 없으면 처음 한 번은 그대로
    assert lic in short[r27["chunk_id"]] and lic not in short[r29["chunk_id"]]
    assert r27["text"].count(lic) == 1                              # 청크 글은 그대로


def test_reimbursement_chunks_keep_regimen_line_only():
    """급여 청크는 위치와 항암요법 줄까지만 질문지에 넣는다. 조건은 후처리가 판정 (2026-12-07, 질문지의 약 70%였음)."""
    from src.recommend.prompt import _reimb_brief
    row = "[9. 유방암 > 3. 고식적 내분비요법 > 가. 투여단계: 1차]\n연번 6\n항암요법: ribociclib + anastrozole\n투여대상: 긴 조건\n① HER2 음성"
    assert _reimb_brief(row) == "[9. 유방암 > 3. 고식적 내분비요법 > 가. 투여단계: 1차]\n연번 6\n항암요법: ribociclib + anastrozole"
    note = "[일반원칙]\n첫 줄\n둘째 줄\n셋째 줄\n넷째 줄"
    assert _reimb_brief(note) == "[일반원칙]\n첫 줄\n둘째 줄"
    assert _reimb_brief("가" * 400).endswith("…") and len(_reimb_brief("가" * 400)) == 301


def test_combination_rows_without_target_line_use_regimen_field():
    """40장 병용요법·기타 약제 행은 '투여대상' 줄이 없고 표 칸이 섞여 앞 줄에 약 이름이 없다. 머리 줄과 청크의 요법 칸을 쓰고,
    요법 칸에 약 이름이 없으면 약 목록을 붙인다 (D #214 2026-12-08: 앞 세 줄만 넣어 ribociclib 등이 빠졌다). 지어낸 글."""
    from src.recommend.prompt import _reimb_brief
    combo = {"reimbursement": {"regimen": ["ribociclib + anastrozole"], "drugs": ["goserelin", "ribociclib", "anastrozole"]}}
    text = "[40. 기타 항암제 병용요법 > 유방암 > 연번 26]\n(열: 항암제 병용요법 / 허가사항)\n연번 26\n허가 글"
    assert _reimb_brief(text, combo) == "[40. 기타 항암제 병용요법 > 유방암 > 연번 26]\n항암요법: ribociclib + anastrozole"
    supp = {"reimbursement": {"regimen": ["G-CSF 주사제"], "drugs": ["pegfilgrastim", "eflapegrastim"]}}
    assert _reimb_brief("[Ⅳ. 기타 약제 > 1. G-CSF 주사제 > 나-1]\n긴 약 이름 줄", supp) == \
        "[Ⅳ. 기타 약제 > 1. G-CSF 주사제 > 나-1]\n항암요법: G-CSF 주사제\n약: pegfilgrastim, eflapegrastim"
    row = "[9. 유방암 > 3. 고식적 내분비요법 > 가. 투여단계: 1차]\n연번 6\n항암요법: ribociclib + anastrozole\n투여대상: 조건"
    assert _reimb_brief(row, combo) == _reimb_brief(row)   # 투여대상 줄이 있으면 예전 그대로

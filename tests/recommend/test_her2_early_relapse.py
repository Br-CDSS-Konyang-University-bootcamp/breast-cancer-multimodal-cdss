"""HER2 양성 조기 재발 (2026-12-07, VC-0112): 보조·선행 항HER2 치료 중이거나 끝낸 뒤 6개월 안에 재발하면 ESMO MBC는
2차 선택지를 권한다. 질문지에 간격을 알려 주고, 1차 유도 청크만 인용한 후보는 지우고, 모두 지워지면 2차 청크를 집어 다시 묻는다.
청크 글은 모두 지어낸 테스트 문장이다 (지침 원문을 옮기지 않는다).
team_project 폴더에서 python -m pytest tests/recommend/test_her2_early_relapse.py
"""
import copy
import json
from datetime import date
from pathlib import Path

from src.recommend.confirmed_input import inputs
from src.recommend.pipeline import recommend
from src.recommend.prompt import her2_early_relapse_days

ROOT = Path(__file__).resolve().parents[2]
CS = json.loads((ROOT / "tests/fixtures/virtual_charts/VC-0112/expected/confirmed_state.json").read_text(encoding="utf-8"))
HER2 = ["HR+/HER2+", "HR-/HER2+"]
META = {"doc_type": "guideline", "source": "ESMO-MBC", "version": "2026-05", "page_start": 1210,
        "evidence": {"loe": "I", "gor": "A"}, "setting": ["metastatic"], "subtype": HER2}
FIRST = {**META, "chunk_id": "t-her2-1l", "line": ["1L"], "drugs": ["docetaxel", "pertuzumab", "trastuzumab"],
         "text": "TEST CHUNK (made up): docetaxel with pertuzumab and trastuzumab first line."}
SECOND = {**META, "chunk_id": "t-her2-2l", "line": ["2L"], "drugs": ["trastuzumab deruxtecan"],
          "text": "TEST CHUNK (made up): trastuzumab deruxtecan second line."}
INDEX = {"booklet_date": "2026-12-01", "overlay_notices": [], "scheduled_count": 0, "in_progress_count": 0}


def days(cs):
    state, record = inputs(cs)
    return her2_early_relapse_days(state, record, cs)


def change(cs, key, value):
    out = copy.deepcopy(cs)
    out["items"][key]["confirmed"] = value
    return out


def opt(therapy, drugs, cid):
    return {"therapy": therapy, "drugs": drugs, "rationale": f"권고된다 [{cid}].", "evidence": "LoE I, GoR A",
            "citations": [cid], "reimbursement": "no_criteria", "reimbursement_reason": "", "reimbursement_citations": []}


def test_gap_days_and_boundaries():
    assert days(CS) == 120   # trastuzumab 보조 종료 490일, 재발 610일
    assert days(change(CS, "recurrence_day", 490 + 183)) == 183
    assert days(change(CS, "recurrence_day", 490 + 184)) is None   # 6개월 넘으면 1차 그대로 (심평원 간주와 같음)
    assert days(change(CS, "recurrence_day", 490 + 307)) is None   # VH-T0561 307일
    assert days(change(CS, "recurrence_day", 300)) == 0            # 보조 trastuzumab 투여 중 재발
    assert days(change(CS, "subtype", "TNBC")) is None
    assert days(change(CS, "setting.line_chemo", "2L")) is None     # 이미 고식 1차를 받은 환자는 해당 없음
    no_her2 = [r for r in CS["items"]["prior_regimens"]["confirmed"]
               if not {"trastuzumab", "pertuzumab"} & set(r["drugs"])]
    assert days(change(CS, "prior_regimens", no_her2)) is None    # 보조 항HER2 없음


def test_first_line_dropped_and_retry_names_second_line_chunks():
    prompts = []
    answers = [{"options": [opt("Docetaxel + pertuzumab + trastuzumab", ["docetaxel", "pertuzumab", "trastuzumab"],
                                FIRST["chunk_id"])]},
               {"options": [opt("T-DXd", ["trastuzumab deruxtecan"], SECOND["chunk_id"])]}]

    def llm(text):
        prompts.append(text)
        return answers[len(prompts) - 1]

    rec, log, errors = recommend(CS, [], [FIRST, SECOND], [], llm, INDEX, "fake", date(2026, 12, 7))
    assert '"her2_early_relapse_days": 120' in prompts[0]
    assert any("1차 유도 권고는 해당 없음" in m for m in log)
    assert len(prompts) == 2 and f"2차 치료 지침 청크 ID: {SECOND['chunk_id']}" in prompts[1]
    assert [o["therapy"] for o in rec["options"]] == ["T-DXd"] and errors == []


def test_late_relapse_keeps_first_line():
    late = change(CS, "recurrence_day", 490 + 400)
    rec, log, _ = recommend(late, [], [FIRST, SECOND], [], lambda p: {"options": [
        opt("Docetaxel + pertuzumab + trastuzumab", ["docetaxel", "pertuzumab", "trastuzumab"], FIRST["chunk_id"])]},
                            INDEX, "fake", date(2026, 12, 7))
    assert [o["therapy"] for o in rec["options"]] == ["Docetaxel + pertuzumab + trastuzumab"]
    assert not any("1차 유도" in m for m in log)

"""지침 청크가 없으면 LLM을 부르지 않고 바로 '지침 검색 결과 없음' (A 결정 2026-12-07).
team_project 폴더에서 python -m pytest tests/recommend/test_no_chunks.py
"""
from datetime import date

from src.recommend.pipeline import recommend_state

RECORD = {"patient_ref": "T", "subtype": "TNBC", "setting": {"disease": "early", "line": "palliative"},
          "records": [], "tests_needed": []}
INDEX = {"booklet_date": "2026-12-01", "overlay_notices": [], "scheduled_count": 0, "in_progress_count": 0}


def test_no_guideline_chunks_skips_llm():
    calls = []
    rec, log, errors = recommend_state({}, RECORD, [], [], lambda p: calls.append(p) or {"options": []}, INDEX, "fake",
                                       date(2026, 12, 7))
    assert calls == [] and errors == []
    assert rec["options"] == [] and rec["out_of_scope"] and rec["out_of_scope_reason"] == "지침 검색 결과 없음"
    assert "지침 검색 결과 없음이라 LLM을 부르지 않음" in log

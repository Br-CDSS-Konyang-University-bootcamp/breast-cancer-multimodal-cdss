# 청크 차수(line) 보정표 시험 (B #195 부탁, 2026-12-02)
import csv
import json
import re
from pathlib import Path

from src.rag import line_overrides as lo
from src.rag.chunk_common import BASE_DIR, CHUNKS_DIR

ROOT = Path(__file__).resolve().parents[2]


def _chunks():
    return {c["chunk_id"]: c for c in json.loads((CHUNKS_DIR / "esmo_chunks.json").read_text(encoding="utf-8"))}


def test_chunk_file_follows_the_override_table():
    overrides = lo.load_overrides()
    chunks = _chunks()
    assert overrides and set(overrides) <= set(chunks)
    assert {k: chunks[k]["line"] for k in overrides} == overrides   # python -m src.rag.line_overrides 반영됨
    assert all(chunks[k].get("chunk_kind") == "recommendation" for k in overrides)


def test_overrides_do_not_take_answers_away_from_neoadjuvant_decisions():
    # adjuvant로 바꾼 청크가 수술 전 결정의 C 정답(가상 차트)이나 평가 문제집 선행 문항 정답이면 안 된다
    import sys, types
    sys.modules.setdefault("sentence_transformers", types.SimpleNamespace(SentenceTransformer=None, CrossEncoder=None))
    from src.rag.retrieve import from_confirmed_state
    adjuvant_only = {k for k, v in lo.load_overrides().items() if v == ["adjuvant"]}
    bad = []
    for path in (ROOT / "tests" / "fixtures" / "virtual_charts").glob("*/expected/guideline.json"):
        exp = json.loads(path.read_text(encoding="utf-8"))
        _, _, lines = from_confirmed_state(json.loads((path.parent / "confirmed_state.json").read_text(encoding="utf-8")))
        if "neoadjuvant" in lines["guideline"]:
            bad += [(path.parts[-3], c) for c in exp["expected_chunks"] + exp.get("expected_supportive", []) if c in adjuvant_only]
    with open(BASE_DIR / "data" / "eval" / "rag_eval_cases.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["line"] == "neoadjuvant":
                bad += [(row["case_id"], c) for c in re.findall(r"esmo-[\w-]+", row["expected_chunks"]) if c in adjuvant_only]
    assert bad == []


def test_bad_line_value_is_refused(tmp_path):
    path = tmp_path / "o.csv"
    path.write_text("chunk_id,line,reason,reviewer\nx,later,r,me\n", encoding="utf-8")
    try:
        lo.load_overrides(path)
    except ValueError:
        return
    raise AssertionError("허용하지 않는 차수를 받았다")

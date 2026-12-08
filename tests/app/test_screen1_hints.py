"""화면 1 자동 연결 경고 (hints): 진단 시 나이 → 기준일 나이, 선행 뒤 병기 ↔ pCR (D #211 검토 2026-12-08).

실행 (team_project 폴더): python -m pytest tests/app/test_screen1_hints.py
"""
import json

from src.app.script import screen1 as s

FIX = s.ROOT / "tests" / "fixtures" / "virtual_charts"
BM = s.load_bm()


def draft(case):
    ps = json.loads((FIX / case / "expected" / "patient_state.json").read_text(encoding="utf-8"))
    return s.c.build_draft(ps, BM.assess(ps))["items"]


def put(items, key, value):
    s.c.items_get(items, key)["confirmed"] = value


def test_age_at_index_row_next_to_age_at_diagnosis():
    keys = [r["key"] for r in s.rows(draft("VC-0102"))]
    assert keys.index("age_at_index") == keys.index("age_at_diagnosis") + 1


def test_changed_age_at_diagnosis_moves_age_at_index():
    items = draft("VC-0102")
    dx, at = (s.c.items_get(items, k)["system"] for k in ("age_at_diagnosis", "age_at_index"))
    assert "age_at_index" not in s.hints(items, BM.subtype_of)
    put(items, "age_at_diagnosis", dx + 2)
    assert s.hints(items, BM.subtype_of)["age_at_index"]["value"] == at + 2
    put(items, "age_at_index", at + 2)   # 같이 고쳤으면 경고 없음
    assert "age_at_index" not in s.hints(items, BM.subtype_of)


def test_pcr_follows_ypt0_ypn0():
    items = draft("VC-0105")
    for t, n, pcr, want in (("T0", "negative", "no", "yes"), ("Tis", "negative", "no", "yes"),
                            ("T1c", "negative", "yes", "no"), ("T0", "positive", "yes", "no"),
                            ("T0", "negative", "yes", None), ("T2", "positive", "no", None),
                            ("not_assessed", "negative", "yes", None)):
        put(items, "stage.ypt", t)
        put(items, "stage.ypn", n)
        put(items, "pcr", pcr)
        got = s.hints(items, BM.subtype_of).get("pcr")
        assert (got or {}).get("value") == want, (t, n, pcr, got)

"""가상 차트 전체 흐름 표 (src/app/script/run_flow.py). LLM·색인 없이 저장된 결과 형식으로만 본다. team_project 폴더에서
python -m pytest tests/app
"""
import csv
import json

from src.app.script import run_flow as rf


def fake_result(options, retrieved):
    """화면 2 캐시(c1.json) 형식의 최소 결과."""
    return {"recommendation": {"options": options, "conflicts": ["x"]},
            "ranked": options, "chunks": {cid: {} for cid in retrieved}, "schema_errors": [], "seconds": 12}


def test_guideline_check():
    answer = {"expected_chunks": ["g1", "g2"], "not_expected": ["bad"], "status": "draft"}
    options = [{"therapy": "A", "citations": ["g2"]}, {"therapy": "B", "citations": ["bad"]}]
    got = rf.guideline_check(fake_result(options, ["g1", "g2", "bad"]), answer)
    assert got == {"guideline_answer": "draft", "retrieved": "2/2", "cited": "1/2", "top": "yes", "top_fig": "yes", "wrong": "bad"}
    got = rf.guideline_check(fake_result(options[::-1], ["g2", "bad"]), answer)
    assert got["retrieved"] == "1/2" and got["top"] == "no" and got["top_fig"] == "no"


def test_guideline_check_fig_leaf():
    """1순위가 C의 그림 잎(expected_algorithm)만 인용하면 top은 no, top_fig는 yes. 오답 청크를 같이 인용하면 top_fig도 no."""
    answer = {"expected_chunks": ["g1"], "expected_algorithm": ["leaf"], "not_expected": ["bad"]}
    got = rf.guideline_check(fake_result([{"therapy": "A", "citations": ["leaf"]}], ["leaf"]), answer)
    assert (got["top"], got["top_fig"]) == ("no", "yes")
    got = rf.guideline_check(fake_result([{"therapy": "A", "citations": ["leaf", "bad"]}], ["leaf"]), answer)
    assert got["top_fig"] == "no"


def test_summary(tmp_path):
    """VC-0103 결과는 표에 후보·대조가, 실패한 사례는 이유가, 돌리지 않은 사례는 '실행 안 됨'이 들어간다."""
    options = [{"therapy": "Fulvestrant—palbociclib", "reimbursement": "covered",
                "citations": ["esmo-mbc-2026-05-luminal-1l-0fd38a"]}]
    (tmp_path / "VC-0103").mkdir()
    (tmp_path / "VC-0103" / "c1.json").write_text(
        json.dumps(fake_result(options, ["esmo-mbc-2026-05-luminal-1l-0fd38a"])), encoding="utf-8")
    (tmp_path / "VC-0101").mkdir()
    (tmp_path / "VC-0101" / "error.json").write_text(json.dumps({"error": "ConnectionError: 터널 없음"}), encoding="utf-8")
    path = rf.write_summary(tmp_path, ["VC-0101", "VC-0102", "VC-0103"])
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = {r["case"]: r for r in csv.DictReader(f)}
    assert rows["VC-0103"]["options"] == "Fulvestrant—palbociclib [covered]"
    assert (rows["VC-0103"]["cited"], rows["VC-0103"]["top"], rows["VC-0103"]["conflicts"]) == ("1/1", "yes", "1")
    assert rows["VC-0103"]["decision"] == "내분비 1L / 항암 1L"
    assert rows["VC-0101"]["error"] == "ConnectionError: 터널 없음"
    assert rows["VC-0102"]["error"] == "실행 안 됨"


def test_cases_have_gold_confirmed_state():
    ids = rf.cases()
    assert "VC-0103" in ids and "VC-0129" not in ids and "VC-0106b" not in ids
    assert rf.main(["--out", "unused", "--ids", "VC-0129", "--summary"]) == 2


def test_supportive_column_and_answer(tmp_path):
    """보조 약물은 표의 supportive 열에 따로 적고, C 보조 정답은 보조 칸 인용으로만 센다 (팀 안건 A)."""
    options = [{"therapy": "AI—ribociclib", "reimbursement": "covered", "citations": ["g1"]},
               {"therapy": "BMA (주 후보 칸)", "reimbursement": "no_criteria", "citations": ["bone"]}]
    result = fake_result(options, ["g1", "bone"])
    answer = {"expected_chunks": ["g1"], "expected_supportive": ["bone"], "status": "reviewed"}
    assert rf.guideline_check(result, answer)["supp_cited"] == "0/1"   # 주 후보 칸의 골 보호제는 세지 않는다
    result["recommendation"]["supportive_options"] = [{"therapy": "denosumab", "reimbursement": "covered", "citations": ["bone"]}]
    assert rf.guideline_check(result, answer)["supp_cited"] == "1/1"
    assert "supp_cited" not in rf.guideline_check(result, {"expected_chunks": ["g1"]})
    (tmp_path / "VC-0108").mkdir()
    (tmp_path / "VC-0108" / "c1.json").write_text(json.dumps(result), encoding="utf-8")
    path = rf.write_summary(tmp_path, ["VC-0108"])
    with open(path, encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    assert row["supportive"] == "denosumab [covered]"


def test_saved_recommendation_from_other_booklet_is_remade(tmp_path, monkeypatch):
    """저장된 추천(화면 2 캐시, run_flow c1.json)의 공고책자 판이 지금 판(index_status.json)과 다르면 다시 만든다
    (D #188). 판이 같거나 저장본에 판이 없으면(옛 결과) 그대로 쓴다."""
    from src.app.script import screen2 as s2
    status = tmp_path / "index_status.json"
    status.write_text(json.dumps({"index_status": {"booklet_date": "2026-12-01"}}), encoding="utf-8")
    monkeypatch.setattr(s2, "INDEX_STATUS", status)
    rec = s2.Recommender(bm=None, rec_dir=tmp_path / "recs")

    def save(booklet):
        p = rec.path("VC-T", 1)
        p.parent.mkdir(parents=True, exist_ok=True)
        idx = {"booklet_date": booklet} if booklet else {}
        p.write_text(json.dumps({"recommendation": {"options": [], "index_status": idx}}), encoding="utf-8")
    save("2026-11-01")
    data, stale = rec.saved("VC-T", 1)
    assert data is None and "2026-11-01" in stale and "2026-12-01" in stale
    assert rec.status("VC-T", 1)["stage"] == "none"
    save("2026-12-01")
    assert rec.saved("VC-T", 1)[0] is not None and rec.status("VC-T", 1)["stage"] == "done"
    save(None)
    assert rec.saved("VC-T", 1)[0] is not None

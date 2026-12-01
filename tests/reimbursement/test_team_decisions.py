"""#184 뒤 A·B·D 결정 (2026-12-01)이 지금 급여 청크에 들어 있는지.

공고 가공물(청크 파일)은 git에 없으므로 파일이 있을 때만 돈다. 행은 책자 날짜를 뺀 이름으로 찾는다.
"""
import json
import re
from pathlib import Path

import pytest

CHUNKS = Path(__file__).resolve().parents[2] / "data" / "reimbursement" / "chunks" / "reimbursement_chunks_current.jsonl"


@pytest.fixture(scope="module")
def rows():
    if not CHUNKS.exists():
        pytest.skip("급여 청크 파일 없음 (공고 가공물이라 git에 없음)")
    with open(CHUNKS, encoding="utf-8") as f:
        return {re.sub(r"^hira-booklet-\d{8}-", "", c["chunk_id"]): c for c in map(json.loads, f)}


def _cond(rows, key):
    return rows[key]["reimbursement"]["conditions"]


def _fields(cond):
    return {(x["field"], x["op"], json.dumps(x["value"], ensure_ascii=False)) for x in cond.get("all_of") or []}


def test_r21_alternative_ec_is_paid_only_because_r05_covers_r21(rows):
    """combo-r21의 EC(epirubicin)를 급여로 보는 근거: 9장 선행 HER2 음성 r05(EC)의 조건을 r21 환자가 모두 만족한다.
    r21: TNBC + stage II~III (+ 선행). r05: HER2 음성(low·ultralow 포함) + stage II~III. TNBC는 HER2 음성이다.
    두 행 조건이 바뀌면 이 시험이 실패한다. 그때 EC 급여 판단을 다시 본다 (팀 해석, 심평원 확인 전)."""
    r21, r05 = _cond(rows, "combo-r21"), _cond(rows, "bc-neo-her2neg-r05")
    assert rows["bc-neo-her2neg-r05"]["reimbursement"]["stage"] == r21["line_rule"]["stage"] == "neoadjuvant"
    implied_by_r21 = _fields(r21) | {("her2", "in", json.dumps(["negative", "low", "ultralow"]))}   # TNBC -> HER2 음성
    assert ("subtype", "eq", '"TNBC"') in _fields(r21)
    assert _fields(r05) <= implied_by_r21, _fields(r05) - implied_by_r21
    assert not (r05.get("any_of") or r05.get("any_of_exceptions") or r05.get("stage_rules"))
    regs = rows["combo-r21"]["reimbursement"]["regimens"]
    assert {g["copay_by_drug"].get("epirubicin") for g in regs} == {None, "급여"}
    assert {g["copay_by_drug"]["carboplatin"] for g in regs} == {"100/100"}
    assert {g["copay_by_drug"]["pembrolizumab"] for g in regs} == {"100/100"}


def test_no_copay_left_as_unknown(rows):
    """'확인 필요'를 만드는 곳이 없다 (B recommendation.json에도 넣지 않기로 함)."""
    for c in rows.values():
        for g in (c.get("reimbursement") or {}).get("regimens") or []:
            assert "확인 필요" not in g["copay_by_drug"].values(), c["chunk_id"]


def test_r24_excluded_r25_kept_for_real_second_line(rows):
    """r24: 비고 '공고 범위 제외'뿐 -> human_review에 두어 B가 행 전체를 뺀다.
    r25: '(※)에 의해 투여한 환자에 한하여' 제외 -> (※) 간주 갈래를 빼고 문구는 notes로. 실제 2차 이상은 r25."""
    assert "공고 범위 제외" in _cond(rows, "combo-r24")["human_review"]
    r25 = _cond(rows, "combo-r25")
    assert r25["counts_as_prior_line"] == []
    assert not r25.get("human_review")
    assert {"단, (※)에 의해 투여한 환자에 한하여 적용됨", "공고 범위 제외"} <= set(r25["notes"])
    assert r25["line_rule"] == {"stage": "palliative_chemo", "line": "2차 이상"}


def test_ribociclib_high_risk_stays_unmapped(rows):
    """'재발 위험이 높은'은 공고·허가 문구에 정의가 없어 자동 판정하지 않는다 (확인 기준은 schema_proposal.md)."""
    for n in (26, 27, 28, 29):
        cond = _cond(rows, f"combo-r{n}")
        assert "재발 위험이 높은" in cond["unmapped"], n
        assert ("stage_group", "gte", '"II"') in _fields(cond) and ("stage_group", "lte", '"III"') in _fields(cond)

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


def test_human_review_reclassified(rows):
    """human_review는 환자를 뺄 수 있는데 데이터로 판정할 수 없는 조건만 (B 제안, D 검토 2026-12-02).
    안내·기관 요건·급여를 넓히는 예외는 notes, 판정할 수 있는 것은 조건으로 옮겼다."""
    left = {k for k, c in rows.items() if (c.get("reimbursement") or {}).get("conditions", {}).get("human_review")}
    assert left == {"combo-r24", "supp-gcsf-b2",
                    "supp-dexrazoxane-1", "supp-dexrazoxane-2", "supp-dexrazoxane-3"}
    # 확인 시점 안내는 menopause 조건이 이미 있는 행에서만 notes
    for k in ("bc-adj-r01", "bc-adj-r02", "combo-r26", "combo-r27"):
        cond = _cond(rows, k)
        assert any(x["field"] == "menopause" for x in cond["all_of"]), k
        assert any("폐경은 약제 전환 시점" in n for n in cond["notes"]), k
    # exemestane(r03)은 '폐경 후'가 따로 없어 이 문구가 유일한 폐경 조건이다 -> menopause 조건으로
    assert ("menopause", "eq", '"postmenopausal"') in _fields(_cond(rows, "bc-adj-r03"))
    # '타목시펜을 포함하여 총 5년'은 r03과 같은 방식의 투여기간 조건
    for k in ("bc-adj-r01", "combo-r26"):
        assert any(x["field"] == "treatment_years" and x["value"] == 5
                   and set(x.get("of", {}).get("drugs", [])) == {"tamoxifen", "anastrozole"}
                   for x in _cond(rows, k)["all_of"]), k
    # 기관 요건은 notes. '6개월 이후 재발한 경우 포함'은 팀 결정(2026-12-08)으로 조건이 됐다 (아래 테스트)
    for k in ("bc-pal-chemo-1l-r06", "bc-pal-chemo-1l-r07"):
        cond = _cond(rows, k)
        assert any(n.startswith("▪급여인정기관") for n in cond["notes"])
        assert cond["human_review"] == []


def test_pembrolizumab_relapse_six_months_after_adjuvant(rows):
    """고식 1차 r06·r07 '※ 수술후보조요법 치료 종료 후 6개월 이후 재발한 경우 포함'은 6개월 안 재발을 뺀다
    (팀 결정 A 2026-12-08, KEYNOTE-355). 보조요법을 받았으면 종료 후 183일 초과 뒤 재발만 충족."""
    phrase = "※ 수술후보조요법 치료 종료 후 6개월 이후 재발한 경우 포함"
    for n in (6, 7):
        cond = _cond(rows, f"bc-pal-chemo-1l-r0{n}")
        assert phrase not in cond["human_review"]
        item = [it for it in cond["all_of"] if it["text"] == phrase]
        assert len(item) == 1, n
        it = item[0]
        assert (it["field"], it["op"], it["of"]) == ("prior_drugs", "not_contains", {"setting": ["adjuvant"]})
        assert (it["unless"]["field"], it["unless"]["op"], it["unless"]["value"], it["unless"]["of"]) ==             ("days_end_to_recurrence", "gt", 183, {"setting": ["adjuvant"]})


def test_combination_rows_subtype_from_license(rows):
    """40장 행 아형 태그는 추가 약제의 허가사항 칸으로 (2026-12-09): ribociclib·olaparib 행은 HR+/HER2-만."""
    for n in (26, 27, 28, 29, 31):
        assert rows[f"combo-r{n}"]["subtype"] == ["HR+/HER2-"], n
    for n in (21, 24, 25):
        assert rows[f"combo-r{n}"]["subtype"] == ["TNBC"], n
    for n in (22, 23, 30):
        assert rows[f"combo-r{n}"]["subtype"] == ["HR+/HER2-"], n


def test_combo_r31_base_regimen_phrases_are_notes(rows):
    """combo-r31 기존 요법에 붙는 폐경 문구는 notes. 기존 요법은 B가 9장 수술후보조 행으로 판정 (B 답변 2026-12-09).
    olaparib '고위험'은 책자에 정의가 없어 unmapped (9장 주2는 abemaciclib 기준)."""
    cond = _cond(rows, "combo-r31")
    assert cond["human_review"] == []
    assert {"※ 폐경은 약제 전환 시점에 확인 되어야 함",
            "호르몬 수용체 양성인 폐경 전 유방암으로 아래의 하나에 해당하는 경우"} <= set(cond["notes"])
    assert cond["unmapped"] == ["고위험 조기 유방암"]
    assert cond["line_rule"]["stage"] == "adjuvant"

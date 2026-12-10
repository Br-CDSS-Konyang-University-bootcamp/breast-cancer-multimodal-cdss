"""TCGA ① ESMO 경로 답지 (src/virtual_hospital/scripts/esmo_answer.py)."""
from src.virtual_hospital.scripts import esmo_answer as ea


def items(**kw):
    """confirmed_state items 모양. markers.gBRCA는 gbrca=로 준다."""
    gbrca = kw.pop("gbrca", "negative")
    out = {k.replace("__", "."): {"confirmed": v} for k, v in kw.items()}
    out["markers"] = {"gBRCA": {"confirmed": gbrca}}
    return out


def test_saved_answers_match_generator():
    assert ea.main(["--check"]) == 0


def test_tnbc_surgery_first_is_chemo_not_adjuvant_pembrolizumab():
    ids, _ = ea.choose(items(subtype="TNBC", stage__pt="T2", stage__pn="positive", gbrca="positive"))
    assert ids == ["E-TN2", "E-TNB"]
    doc = ea.answer("X", items(subtype="TNBC", stage__pt="T2", stage__pn="positive"), ea._rules(), ea._chunk_pages())
    assert ea.PREFIX + "tnbc-2b961c" in doc["not_expected"] and ea.PREFIX + "tnbc-725b0b" in doc["expected_chunks"]


def test_tnbc_pt1_without_letter_is_unresolved():
    doc = ea.answer("X", items(subtype="TNBC", stage__pt="T1", stage__pn="negative"), ea._rules(), ea._chunk_pages())
    assert doc["status"] == "unresolved" and doc["expected_chunks"] == []


def test_luminal_paths_follow_molecular_subtype_and_risk():
    base = dict(subtype="HR+/HER2-", stage__pt="T2", stage__pn="positive", menopausal_status="postmenopausal")
    assert ea.choose(items(**base, molecular_subtype="Luminal B(HER2 negative)",
                           high_risk_early={"hira": "yes", "esmo": "yes"}))[0] == ["E-LB", "E-ABE"]
    assert ea.choose(items(**base, molecular_subtype="Luminal A", high_risk_early={"hira": "no", "esmo": "no"}))[0] == ["E-LAL"]
    assert ea.choose(items(**base, molecular_subtype="Luminal A", high_risk_early={"hira": "unknown", "esmo": "unknown"}))[0] \
        == ["E-LA-U"]
    doc = ea.answer("X", items(**base, molecular_subtype="Luminal A", high_risk_early={"hira": "no", "esmo": "no"}),
                    ea._rules(), ea._chunk_pages())
    assert doc["expected_algorithm"] == [ea.PREFIX + "fig4-0196bf"] and ea.PREFIX + "hrpos-0656d9" in doc["expected_chunks"]


def test_her2_paths_by_pathologic_stage():
    assert ea.choose(items(subtype="HR-/HER2+", stage__pt="T1c", stage__pn="negative"))[0] == ["E-H1"]
    assert ea.choose(items(subtype="HR+/HER2+", stage__pt="T2", stage__pn="negative"))[0] == ["E-H2", "E-HHR"]
    assert ea.choose(items(subtype="HR-/HER2+", stage__pt="T1c", stage__pn="positive"))[0] == ["E-H3"]


def test_review_marks_survive_only_while_expected_chunks_stay_the_same():
    it = items(subtype="TNBC", stage__pt="T1b", stage__pn="negative")
    doc = ea.answer("VH-X", it, ea._rules(), ea._chunk_pages())
    kept = {"VH-X": {"expected": ea._short(doc), "status": "reviewed", "reviewer": "C", "reviewed_on": "2026-12-10", "note": ""}}
    assert ea.review_rows({"VH-X": doc}, {"VH-X": it}, kept)[0]["status"] == "reviewed"
    changed = {"VH-X": kept["VH-X"] | {"expected": "tnbc-777c34"}}
    assert ea.review_rows({"VH-X": doc}, {"VH-X": it}, changed)[0]["status"] == "draft"


def test_abemaciclib_follows_esmo_stage_iii_or_high_risk_not_hira():
    # VH-T0131 (C 검수 2026-12-10): pT4b pN+ III기인데 림프절 수가 없어 HIRA 고위험 unknown → ESMO 기준으로 켠다
    base = dict(subtype="HR+/HER2-", molecular_subtype="Luminal B(HER2 negative)", menopausal_status="postmenopausal")
    unknown = {"hira": "unknown", "esmo": "unknown"}
    assert ea.choose(items(**base, stage__pt="T4b", stage__pn="positive", stage__group="IIIB", high_risk_early=unknown))[0] \
        == ["E-LB", "E-ABE"]
    assert ea.choose(items(**base, stage__pt="T2", stage__pn="positive", stage__group="IIB",
                           high_risk_early={"hira": "unknown", "esmo": "yes"}))[0] == ["E-LB", "E-ABE"]
    assert ea.choose(items(**base, stage__pt="T2", stage__pn="positive", stage__group="IIB", high_risk_early=unknown))[0] \
        == ["E-LB"]

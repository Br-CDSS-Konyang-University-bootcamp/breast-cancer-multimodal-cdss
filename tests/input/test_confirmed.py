"""화면 1 확정값 (src/input/script/confirmed.py). team_project 폴더에서 python -m pytest tests/input/test_confirmed.py

가상 차트마다 A의 patient_state 정답 + B의 assess() 결과로 초안을 만들고,
빈 필수 칸을 채우면 schemas/confirmed_state.json을 통과하는지 본다.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from src.input.script import confirmed as c

ROOT = Path(__file__).resolve().parents[2]
CHARTS = ROOT / "tests" / "fixtures" / "virtual_charts"
CASES = sorted(p.parents[1].name for p in CHARTS.glob("*/expected/patient_state.json"))

# B 파일 이름에 쉼표가 있어 파일 경로로 불러온다 (tests/biomarker/test_bm.py와 같음)
_spec = importlib.util.spec_from_file_location("bm", ROOT / "src" / "biomarker" / "BM1_ER,PR,HER2,Ki_67,subtype.py")
bm = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("bm", bm)
_spec.loader.exec_module(bm)


def load(case, name):
    with open(CHARTS / case / "expected" / name, encoding="utf-8") as f:
        return json.load(f)


def draft_of(case):
    ps = load(case, "patient_state.json")
    return c.build_draft(ps, bm.assess(ps))


def fill_required(draft):
    """빈 필수 칸을 스키마의 첫 허용 값으로 채운다 (의사가 고른 것처럼)."""
    rules = c.item_rules()
    for key in draft["needs"]["required"]:
        draft = c.set_item(draft, key, rules[key]["enum"][0], reason="시험: 의사 선택")
    return draft


@pytest.mark.parametrize("case", CASES)
def test_draft_passes_schema_after_required(case):
    draft = fill_required(draft_of(case))
    assert draft["needs"]["required"] == []
    doc, errors = c.to_confirmed_state(draft, "user-test", "2026-10-30T09:00:00+09:00")
    assert errors == [], errors
    assert "needs" not in doc


def test_vc0103_matches_hand_made():
    """손으로 만든 VC-0103 확정 예시 (2026-10-21)의 confirmed 값과 같다. 요법은 그때 있던 칸만 비교."""
    doc, errors = c.to_confirmed_state(draft_of("VC-0103"), "user-test")
    assert errors == []
    hand = load("VC-0103", "confirmed_state.json")
    assert doc["decision_context"] == hand["decision_context"]
    assert doc["index_day"] == hand["index_day"]
    for key in c.item_keys(hand["items"]):
        mine = c.items_get(doc["items"], key)["confirmed"]
        want = c.items_get(hand["items"], key)["confirmed"]
        if key == "prior_regimens":
            mine = [{k: r[k] for k in want[0]} for r in mine]
        assert mine == want, key


def test_set_item_status_and_reason():
    draft = draft_of("VC-0103")
    changed = c.set_item(draft, "setting.line_endocrine", "2L")
    it = changed["items"]["setting.line_endocrine"]
    assert it["status"] == "changed"
    _, errors = c.to_confirmed_state(changed, "user-test")
    assert any("reason" in e for e in errors)

    with_reason = c.set_item(draft, "setting.line_endocrine", "2L", reason="외부 병원 내분비 1차 기록 확인")
    assert c.to_confirmed_state(with_reason, "user-test")[1] == []

    with pytest.raises(ValueError):
        c.set_item(draft, "setting.line_endocrine", "unknown")
    with pytest.raises(ValueError):
        c.set_item(draft, "high_risk_early", {"hira": "yes", "esmo": "bad"})

    back = c.set_item(changed, "setting.line_endocrine", "1L")
    assert back["items"]["setting.line_endocrine"]["status"] == "confirmed"
    assert draft["items"]["setting.line_endocrine"]["confirmed"] == "1L"   # 원본은 그대로


def test_required_follow_disease_and_subtype():
    draft = draft_of("VC-0103")
    early = c.set_item(draft, "setting.disease", "early", reason="시험")
    assert early["decision_context"] == "early"
    assert "setting.phase" in early["needs"]["required"]
    tnbc = c.set_item(draft, "subtype", "TNBC", reason="시험")
    assert {"dfi_days", "markers.PD-L1"} <= set(c.required_items(tnbc["items"]))
    assert "menopausal_status" not in c.required_items(tnbc["items"])


@pytest.mark.parametrize("statuses, want", [
    (["positive", "not_recorded"], "positive"),
    (["vus", "negative"], "vus"),
    (["negative", "negative"], "negative"),
    (["negative", None], None),
    (["negative", "not_recorded"], None),
    (["not_done", "not_done"], "not_done"),
    (["not_recorded", "not_recorded"], "not_recorded"),
    (["unknown", "negative"], None),
])
def test_merge_genes(statuses, want):
    assert c._merge_genes(statuses) == want


def test_merged_gene_detail_keeps_each_gene():
    """gBRCA 칸은 두 유전자를 합친 값이고, 유전자별 값은 detail에 남긴다. B가 확정값만 읽어도 gBRCA1만 양성인 환자의
    gBRCA2를 양성으로 바꾸지 않게 (2026-12-07)."""
    ps = load("VC-0103", "patient_state.json")
    br = bm.assess(ps)
    br["records"] = [r for r in br["records"] if r["marker"] not in ("gBRCA1", "gBRCA2")] + [
        {**r, "marker": m, "status": s} for r in br["records"][:1] for m, s in (("gBRCA1", "positive"), ("gBRCA2", "negative"))]
    item = c.items_get(c.build_draft(ps, br)["items"], "markers.gBRCA")
    assert item["system"] == "positive"
    assert item["detail"] == {"gBRCA1": "positive", "gBRCA2": "negative"}


@pytest.mark.parametrize("t, ln, grade, ki67, want", [
    ("T2", 4, 2, 10, {"hira": "yes", "esmo": "yes"}),
    ("T3", 1, 2, 10, {"hira": "yes", "esmo": "yes"}),
    ("T2", 2, 3, 10, {"hira": "yes", "esmo": "yes"}),
    ("T2", 2, 2, 25, {"hira": "no", "esmo": "yes"}),
    ("T2", 2, 2, 10, {"hira": "no", "esmo": "no"}),
    ("T2", 0, 3, 40, {"hira": "no", "esmo": "no"}),
    ("T2", None, 3, 40, {"hira": "unknown", "esmo": "unknown"}),
    ("T2", 2, "not_recorded", None, {"hira": "unknown", "esmo": "unknown"}),
])
def test_high_risk(t, ln, grade, ki67, want):
    assert c._high_risk(t, ln, grade, ki67) == want


def test_ln_count_from_yptnm():
    """선행 항암 뒤 수술(VC-0119)은 림프절 수가 ypTNM 값 안에만 있다. 그 수로 재발 고위험군을 판정한다."""
    items = draft_of("VC-0119")["items"]
    assert items["stage.positive_ln_count"]["confirmed"] == 2
    assert items["stage.positive_ln_count"]["evidence_refs"]
    assert items["high_risk_early"]["confirmed"] == {"hira": "yes", "esmo": "yes"}


def test_yp_items_and_patient_items():
    """2단계 칸 (2026-12-03): 선행 뒤 수술 병기는 ypTNM에서, 없으면 해당 없음. 성별·진단 시 나이·조직형·ECOG는 patient_state 값."""
    items = draft_of("VC-0119")["items"]   # ypT2 ypN1a 25 mm
    assert [items[k]["confirmed"] for k in ("stage.ypt", "stage.ypn", "stage.yp_size_mm")] == ["T2", "positive", 25]
    assert items["stage.ypt"]["evidence_refs"]
    items = draft_of("VC-0103")["items"]
    assert [items[k]["confirmed"] for k in ("stage.ypt", "stage.ypn", "stage.yp_size_mm")] == ["not_applicable"] * 3
    ps = load("VC-0103", "patient_state.json")
    assert items["sex"]["confirmed"] == "female"
    assert items["age_at_diagnosis"]["confirmed"] == ps["fields"]["patient"]["age"]["value"]
    assert items["histology"]["confirmed"] == "IDC"
    assert items["ecog"]["confirmed"] == ps["fields"]["patient"]["ecog"]["value"]
    ps["fields"]["stage"]["yptnm"] = {"status": "not_recorded"}   # 수술했지만 병기 기록 없음: 의사가 채울 빈 칸
    ps["fields"]["patient"].pop("ecog")
    items = c.build_draft(ps, bm.assess(ps))["items"]
    assert items["stage.ypt"]["confirmed"] is None and items["ecog"]["confirmed"] == "not_recorded"


def test_stage_c_p_items_and_derived_t_n():
    """병기 칸 (2026-12-03): c·p·yp를 따로 확정하고, stage.t·n·size_mm은 기준(detail.basis) 칸을 따라 자동으로 채운다."""
    draft = draft_of("VC-0107")   # 수술 먼저: pT1c pN0 18 mm, basis p
    items = draft["items"]
    assert items["stage.t"]["detail"] == {"basis": "p"} and items["stage.t"]["system_source"] == "derived"
    assert [items[k]["confirmed"] for k in ("stage.t", "stage.n", "stage.size_mm")] ==         [items[k]["confirmed"] for k in ("stage.pt", "stage.pn", "stage.p_size_mm")]
    draft = c.set_item(draft, "stage.pt", "T2", reason="병리 보고서 재확인")
    draft = c.set_item(draft, "stage.ct", "T3", reason="영상 재확인")
    items = draft["items"]
    assert items["stage.t"]["confirmed"] == "T2" and items["stage.t"]["status"] == "changed"
    assert "stage.pt" in items["stage.t"]["reason"]
    items = draft_of("VC-0124")["items"]   # 선행요법 결정: basis c
    assert items["stage.t"]["detail"] == {"basis": "c"}
    assert items["stage.t"]["confirmed"] == items["stage.ct"]["confirmed"]



def test_metastatic_sites_include_new_imaging_sites():
    """진행 뒤 새로 생긴 전이(VC-0111 뇌, MRI)는 재발·병기 칸에 없고 영상 소견에만 있다. 확정 전이 부위에 더한다."""
    it = draft_of("VC-0111")["items"]["metastatic_sites"]
    assert it["system"] == ["liver", "brain"]
    assert "brain" in it["note"]

@pytest.mark.parametrize("case, want", [
    ("VC-0107", "adjuvant"),       # 투약 전, pTNM 있음 (수술 먼저)
    ("VC-0124", "neoadjuvant"),    # 투약 전, cTNM만 (수술 기록 없음 → 선행 대상)
    ("VC-0117", "adjuvant"),       # 선행 뒤 수술 (ypTNM) → 이번 결정은 보조. B setting.line은 neoadjuvant
])
def test_phase_rule(case, want):
    it = draft_of(case)["items"]["setting.phase"]
    assert it["system"] == want and it["confirmed"] == want
    assert it["system_source"] == "derived"


def test_finalize_versions(tmp_path):
    draft = draft_of("VC-0103")
    p1, doc1, err1 = c.finalize(draft, "user-test", "2026-10-30T09:00:00+09:00", save_dir=tmp_path)
    assert err1 == [] and p1.name == "v1.json"
    assert doc1["visit_type"] == "initial" and doc1["supersedes"] is None
    p2, doc2, _ = c.finalize(draft, "user-test", "2026-10-30T10:00:00+09:00", save_dir=tmp_path)
    assert p2.name == "v2.json"
    assert doc2["visit_type"] == "follow_up"
    assert doc2["supersedes"] == {"version": 1, "confirmed_at": "2026-10-30T09:00:00+09:00"}
    assert json.loads(p1.read_text(encoding="utf-8"))["version"] == 1   # 이전 버전은 그대로


def test_finalize_refuses_missing_required(tmp_path):
    draft = c.set_item(draft_of("VC-0103"), "subtype", None)
    path, _, errors = c.finalize(draft, "user-test", save_dir=tmp_path)
    assert path is None
    assert any(e.startswith("subtype") for e in errors)
    assert not any(tmp_path.iterdir())


def test_yptnm_without_neoadjuvant_drug_is_neoadjuvant():
    """선행 투약 기록이 없어도 ypTNM이 있으면 선행요법 환자 (다른 병원 선행요법). T·N은 cTNM, pCR 칸은 잠그지 않는다."""
    ps = load("VC-0119", "patient_state.json")
    for t in ps["fields"]["treatment_history"]:
        if t["setting"] == "neoadjuvant":
            t["setting"] = "adjuvant"
    items = c.build_draft(ps, bm.assess(ps))["items"]
    assert items["stage.t"]["detail"] == {"basis": "c"}
    assert items["pcr"]["system"] != "not_applicable"


def test_recurrence_type_before_recurrence_surgery_is_other():
    """국소 재발 + 재발 부위 수술 yes라도 판정 기준일이 수술일(관찰일) 전이면 이번 결정은 수술 전 투약(고식) →
    locoregional_other (C가 원발 보조 권고 대신 범위 밖으로 둔다). 수술 뒤면 locoregional_curative."""
    ps = load("VC-0109", "patient_state.json")          # 재발 부위 수술 2022-09-29 = day 1165, 기준일 1190
    assert c.build_draft(ps, bm.assess(ps))["items"]["recurrence_type"]["system"] == "locoregional_curative"
    ps["index_day"] = 1150
    item = c.build_draft(ps, bm.assess(ps))["items"]["recurrence_type"]
    assert item["system"] == "locoregional_other"
    assert "수술 전" in item["note"]
    del ps["fields"]["recurrence"]["surgery"]["observed_date"]   # 수술일을 모르면 예전처럼 완치 목적
    assert c.build_draft(ps, bm.assess(ps))["items"]["recurrence_type"]["system"] == "locoregional_curative"


def test_local_recurrence_palliative_phase():
    """원격 전이 없는 국소 재발의 고식(recurrence_type = locoregional_other)이면 setting.phase = palliative.
    수술 예정 짝 사례(VC-0109-plan)와 수술 뒤 보조 사례(VC-0109)를 비교한다. 고위험 칸은 보조에서만 판정한다."""
    with open(CHARTS / "pairs" / "VC-0109-plan" / "expected" / "patient_state.json", encoding="utf-8") as f:
        ps = json.load(f)
    items = c.build_draft(ps, bm.assess(ps))["items"]
    assert items["recurrence_type"]["system"] == "locoregional_other"
    assert items["setting.phase"]["system"] == "palliative"
    assert draft_of("VC-0109")["items"]["setting.phase"]["system"] == "adjuvant"


def test_local_recurrence_palliative_lines_in_draft():
    """국소 재발 고식(VC-0109-plan)은 B가 내분비·항암 차수를 채우고 화면 1에 차수 칸이 보인다. 스키마를 통과한다."""
    from src.app.script import screen1 as s1
    with open(CHARTS / "pairs" / "VC-0109-plan" / "expected" / "patient_state.json", encoding="utf-8") as f:
        ps = json.load(f)
    draft = c.build_draft(ps, bm.assess(ps))
    items = draft["items"]
    assert (items["setting.line_endocrine"]["system"], items["setting.line_chemo"]["system"]) == ("1L", "1L")
    rows = {r["key"]: r for r in s1.rows(items)}
    assert rows["setting.line_endocrine"]["applies"] and rows["setting.line_chemo"]["applies"]
    doc, errors = c.to_confirmed_state(fill_required(draft), "user-test", "2026-11-16T09:00:00+09:00")
    assert errors == [], errors

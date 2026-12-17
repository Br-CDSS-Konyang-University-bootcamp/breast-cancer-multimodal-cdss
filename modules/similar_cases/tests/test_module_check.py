"""module.py check(): which patients get the button (DB is in the repo)."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("similar_cases_module", Path(__file__).resolve().parents[1] / "module.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TCGA = {"id": "VH-T0001", "source": "TCGA", "subtype": "HR+/HER2−", "age": 50}


def test_post_surgery_patient_is_on():
    assert mod.check(TCGA) is None


def test_biopsy_stage_patient_is_off():
    assert mod.check(dict(TCGA, id="VH-B0001", source="BCNB")) == mod.BIOPSY_REASON
    assert mod.check(dict(TCGA, id="VH-B0002", source=None)) == mod.BIOPSY_REASON


def test_neoadjuvant_patient_is_off():
    assert mod.check(dict(TCGA, neoadjuvant=True)) == "선행항암 · 비활성"


def test_query_patient_is_not_its_own_neighbour(tmp_path, monkeypatch):
    """가상 병원 환자의 원래 TCGA 기록은 결과에서 빠진다 (대응표로 찾음)"""
    import pandas as pd
    pts = pd.read_csv(mod.DB_DIR / "patients.csv")
    r = pts[pts.subtype == "HR+/HER2-"].iloc[0]
    tmp = tmp_path / "source_map.csv"
    tmp.write_text(f"vp_id,dataset,source_id\nVH-TEST1,TCGA-BRCA,{r.pid}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "SOURCE_MAP", tmp)
    patient = {"id": "VH-TEST1", "source": "TCGA", "subtype": "HR+/HER2−", "age": int(r.age), "pt": r.pt, "pn": r.pn}
    out = mod.run(patient, {})["data"]
    assert r.pid not in [n["patient_ref"] for n in out["neighbors"]]
    assert all("vh_ref" in n for n in out["neighbors"])


def test_vh_patient_uses_own_tcga_slide(tmp_path, monkeypatch):
    """h5가 없어도 가상 병원 환자는 원래 TCGA 슬라이드 특징(검색 DB 저장값)으로 사진까지 비교한다 (12/17)"""
    import pandas as pd
    pts = pd.read_csv(mod.DB_DIR / "patients.csv")
    r = pts[pts.subtype == "HR+/HER2-"].iloc[0]
    tmp = tmp_path / "source_map.csv"
    tmp.write_text(f"vp_id,dataset,source_id\nVH-TEST1,TCGA-BRCA,{r.pid}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "SOURCE_MAP", tmp)
    patient = {"id": "VH-TEST1", "source": "TCGA", "subtype": "HR+/HER2−", "age": int(r.age), "pt": r.pt, "pn": r.pn}
    out = mod.run(patient, {})["data"]
    assert out["query"]["embedding"] and out["query"]["slide_tiles"] == "matched"
    assert out["input"]["basis"].startswith("사진")
    assert all(n["similarity"] is not None for n in out["neighbors"])
    assert r.pid not in [n["patient_ref"] for n in out["neighbors"]]
    # 대응표에 없는 환자는 지어내지 않고 사진 없이
    monkeypatch.setattr(mod, "SOURCE_MAP", tmp_path / "none.csv")
    out = mod.run(patient, {})["data"]
    assert out["query"]["embedding"] is None and "사진 없음" in out["input"]["basis"]


def test_vh_patient_not_in_db_uses_vh_slide_features(tmp_path, monkeypatch):
    """검색 DB에 없는 가상 병원 환자는 가상 병원 슬라이드 특징(tcga_hoptimus0.npz)으로 사진 비교 (12/17)"""
    import numpy as np
    import pandas as pd
    import pytest
    if not mod.VH_FEATURES.is_file():
        pytest.skip("가상 병원 슬라이드 특징 파일 없음")
    pts = pd.read_csv(mod.DB_DIR / "patients.csv")
    z = np.load(mod.VH_FEATURES)
    pid = next(str(n)[:12] for n, p in zip(z["names"], z["pooling"]) if str(n)[:12] not in set(pts.pid) and str(p) == "mean_tumor")
    tmp = tmp_path / "source_map.csv"
    tmp.write_text(f"vp_id,dataset,source_id\nVH-TEST2,TCGA-BRCA,{pid}\n", encoding="utf-8")
    monkeypatch.setattr(mod, "SOURCE_MAP", tmp)
    patient = {"id": "VH-TEST2", "source": "TCGA", "subtype": "HR+/HER2−", "age": 55, "pt": "T2", "pn": "N0"}
    out = mod.run(patient, {})["data"]
    assert out["query"]["embedding"] and out["query"]["slide_tiles"] == "matched"
    assert out["input"]["basis"].startswith("사진")
    assert all(n["similarity"] is not None for n in out["neighbors"])

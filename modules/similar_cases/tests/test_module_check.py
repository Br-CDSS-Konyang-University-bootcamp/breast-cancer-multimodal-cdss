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

"""원격 재발 위험 module.py 시험 (가짜 결과 폴더로, 실제 결과 없이). 실행: python -m pytest modules/recurrence/tests"""
import base64
import importlib.util
import json
from pathlib import Path

import pytest

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
spec = importlib.util.spec_from_file_location("recur_module", Path(__file__).resolve().parents[1] / "module.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

PATIENT = {"id": "VH-T0005", "chart_ref": "VH-T0005", "subtype": "HR+/HER2−", "stage": "S5", "neoadjuvant": False}


def fake_record(vp, ok=True):
    return {"id": vp, "title": f"환자 {vp} · 56세", "basis": "TCGA 기관 단위 교차검증", "score": -0.4,
            "prob_10y_distant": 0.034, "group": "low", "group_label": "저위험 (< 5%)", "cuts": [0.05, 0.1],
            "low_risk_mean_prob": 0.038, "score_vs_low_sd": -0.17, "hazard_ratio_vs_low": 0.92,
            "type_contribution": {"증식": -0.27, "기질": 0.14}, "top_genes": [],
            "conditions": [{"label": "HR+/HER2-", "ok": True}, {"label": "Oncotype 검사 권고 대상 (N0)", "ok": ok}],
            "model": {"name": "C2 H&E", "scores_file": "x.csv", "encoder": "h_optimus_0"},
            "image": f"{vp}.png", "disclaimer": "연구용"}


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    (tmp_path / "VH-T0005.json").write_text(json.dumps(fake_record("VH-T0005"), ensure_ascii=False), encoding="utf-8")
    (tmp_path / "VH-T0005.png").write_bytes(PNG)
    (tmp_path / "VH-T0006.json").write_text(json.dumps(fake_record("VH-T0006", ok=False), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("RECUR_RESULTS_DIR", str(tmp_path))
    return tmp_path


def test_check():
    assert rc.check(PATIENT) is None
    assert rc.check(dict(PATIENT, neoadjuvant=True)) == "선행항암 · 비활성"
    assert rc.check(dict(PATIENT, stage="전이")) == "재발 · 전이 장면 · 비활성"
    assert rc.check(dict(PATIENT, subtype="TNBC")) == "HR+/HER2− 환자만"


def test_run_reads_result(outputs):
    out = rc.run(PATIENT, {})
    assert out["summary"] == "저위험 (< 5%) · 10년 원격 재발 확률 3.4%"
    assert out["data"]["status"] == "ok" and out["data"]["image"].startswith("data:image/png;base64,")
    assert out["data"]["warnings"] == []


def test_run_warns_failed_condition(outputs):
    out = rc.run(dict(PATIENT, id="VH-T0006", chart_ref="VH-T0006"), {})
    assert "Oncotype 검사 권고 대상 (N0)" in out["data"]["warnings"][0]


def test_run_without_result(outputs):
    out = rc.run(dict(PATIENT, id="VH-T9999", chart_ref="VH-T9999"), {})
    assert out["summary"] == "예측 결과 없음" and out["data"]["status"] == "no_result"


def test_image_outside_folder_ignored(outputs):
    rec = fake_record("VH-T0005")
    rec["image"] = "../secret.png"
    (outputs / "VH-T0005.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    assert rc.run(PATIENT, {})["data"]["image"] is None

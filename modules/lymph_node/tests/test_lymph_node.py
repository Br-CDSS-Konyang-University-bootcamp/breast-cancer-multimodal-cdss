"""림프절 전이 예측 module.py 시험 (가짜 결과 폴더로, BCNB 데이터 없이). 실행: python -m pytest modules/lymph_node/tests"""
import base64
import importlib.util
import json
from pathlib import Path

import pytest

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
spec = importlib.util.spec_from_file_location("ln_module", Path(__file__).resolve().parents[1] / "module.py")
ln = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ln)


def fake_record(pid, high):
    return {
        "patient_id": f"BCNB-{pid}", "p_node_positive": 0.62 if high else 0.12,
        "risk_label": "전이 의심" if high else "저위험", "threshold": 0.353,
        "threshold_rule": "검증 세트에서 민감도 90% 이상이 되도록 고정", "bin_probs": None,
        "bin_note": "전이 개수(1–2개 vs 3개 이상)는 구분하지 못해 제공하지 않음",
        "alert": "영상 N0이지만 전이 의심" if high else None,
        "slide_image": {"type": "contribution", "uri": f"contribution/all_genbio/test/contrib_{pid}.png", "note": "빨강 · 파랑"},
        "evidence": {"raised_uri": f"contribution/all_genbio/test/raised_{pid}.png",
                     "lowered_uri": f"contribution/all_genbio/test/lowered_{pid}.png", "note": ""},
        "topk_uri": None, "cell_composition": None, "reference": None,
        "disclaimer": "연구용", "model_version": "m2-v2.0", "powered_by": "Powered by GenBio AI",
    }


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    root = tmp_path / "outputs"
    for split, pid, high in (("test", "26", True), ("val", "7", False)):
        (root / "results_json" / split).mkdir(parents=True, exist_ok=True)
        (root / "results_json" / split / f"{pid}.json").write_text(json.dumps(fake_record(pid, high), ensure_ascii=False), encoding="utf-8")
    figs = root / "contribution" / "all_genbio" / "test"
    figs.mkdir(parents=True)
    for name in ("contrib_26.png", "raised_26.png", "lowered_26.png"):
        (figs / name).write_bytes(PNG)
    (tmp_path / "patient_map.csv").write_text("patient_id,bcnb_id\nBC-0427,26\n", encoding="utf-8")
    (tmp_path / "source_map.csv").write_text("vp_id,dataset,source_id\nVH-B0026,BCNB,26\nVH-B0099,BCNB,99\n", encoding="utf-8")
    monkeypatch.setenv("LN_RESULTS_DIR", str(root))
    monkeypatch.setenv("LN_SOURCE_MAP", str(tmp_path / "source_map.csv"))
    return root


def test_info():
    assert ln.MODULE["id"] == "lymph_node"


def test_check_only_bcnb():
    assert ln.check({"id": "VH-B0026", "source": "BCNB"}) is None
    assert ln.check({"id": "BCNB-26"}) is None
    assert ln.check({"id": "X", "bcnb_id": "26"}) is None
    assert ln.check({"id": "VH-T0001", "source": "TCGA"}) == "생검 단계(BCNB) 환자만"
    assert ln.check({"id": "VH-T0043-R", "source": "TCGA 재발"}) == "생검 단계(BCNB) 환자만"


def test_virtual_hospital_source_map(outputs):
    assert ln.bcnb_id({"id": "VH-B0026", "source": "BCNB"}) == "26"
    out = ln.run({"id": "VH-B0026", "chart_ref": "VH-B0026", "source": "BCNB"}, {})
    assert out["data"]["status"] == "ok" and out["data"]["bcnb_id"] == "BCNB-26"
    out = ln.run({"id": "VH-B0099", "source": "BCNB"}, {})     # 연결은 됐지만 결과 파일 없음
    assert out["data"]["status"] == "no_result" and "BCNB-99" in out["data"]["reason"]


def test_mapped_patient_gets_result_and_images(outputs):
    out = ln.run({"id": "BC-0427"}, {})
    assert out["data"]["status"] == "ok" and out["data"]["split"] == "test"
    assert out["summary"].startswith("전이 의심 · 전이 확률 62%")
    imgs = out["data"]["images"]
    assert imgs["slide"].startswith("data:image/png;base64,") and imgs["raised"] and imgs["lowered"]
    assert imgs["cells"] is None and out["data"]["warnings"] == []


def test_bcnb_id_forms(outputs):
    assert ln.bcnb_id({"id": "BCNB-26"}) == "26"
    assert ln.bcnb_id({"id": "X", "bcnb_id": "BCNB-26"}) == "26"
    assert ln.bcnb_id({"id": "X", "bcnb_id": "../26"}) is None
    assert ln.bcnb_id({"id": "BC-9999"}) is None


def test_val_patient_and_cn1_warn(outputs):
    out = ln.run({"id": "BCNB-7", "imaging_cN": "cN1"}, {})
    assert out["data"]["split"] == "val" and len(out["data"]["warnings"]) == 2
    assert out["data"]["images"]["slide"] is None          # 그림 파일 없음 → None, 오류 아님


def test_no_neoadjuvant_warning(outputs):
    out = ln.run({"id": "BC-0427", "neoadjuvant": True}, {})   # 가상 병원 BCNB 환자는 모두 neoadjuvant로 옴
    assert out["data"]["warnings"] == []


def test_missing_result_is_not_an_error(outputs):
    out = ln.run({"id": "VH-B0500", "source": "BCNB"}, {})
    assert out["data"]["status"] == "no_result" and "찾지 못함" in out["data"]["reason"]
    out = ln.run({"id": "BCNB-999"}, {})
    assert out["data"]["status"] == "no_result" and "파일 없음" in out["data"]["reason"]


def test_image_outside_results_dir_refused(outputs, tmp_path):
    (tmp_path / "secret.png").write_bytes(PNG)
    assert ln._image("../secret.png") is None


def test_lowrisk_example_cells_image(outputs):
    """저위험 예시(cell_composition.py --pids)의 핵 윤곽 그림은 lowrisk_examples/ 아래에 있어도 읽힌다"""
    rec = fake_record("6", False)
    rec["cell_composition"] = {"available": True, "example": True, "epithelial": 0.7, "random_epithelial": 0.4,
                               "image_uri": "cells/all_genbio_x1.5/lowrisk_examples/lowered_cells_6.png"}
    (outputs / "results_json" / "test" / "6.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    d = outputs / "cells" / "all_genbio_x1.5" / "lowrisk_examples"
    d.mkdir(parents=True)
    (d / "lowered_cells_6.png").write_bytes(PNG)
    out = ln.run({"id": "BCNB-6"}, {})
    assert out["summary"].startswith("저위험")
    assert out["data"]["images"]["cells"].startswith("data:image/png;base64,")
    assert out["data"]["result"]["cell_composition"]["example"] is True

"""원격 재발 위험 module.py 시험 (임시 DB로, 진짜 DB 없이). 실행: python -m pytest modules/recurrence/tests

필요 패키지: numpy · pandas · matplotlib · scikit-learn · joblib (없으면 DB 시험은 건너뜀).
"""
import importlib.util
import io
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("recur_module", HERE / "module.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

PATIENT = {"id": "VH-T0005", "chart_ref": "VH-T0005", "subtype": "HR+/HER2−", "stage": "S5", "neoadjuvant": False}
NEW = {"id": "VH-X0001", "chart_ref": "VH-X0001", "subtype": "HR+/HER2−", "stage": "S5", "neoadjuvant": False}


def test_check():
    assert rc.check(PATIENT) is None
    assert rc.check(dict(PATIENT, neoadjuvant=True)) == "선행항암 · 비활성"
    assert rc.check(dict(PATIENT, stage="전이")) == "재발 · 전이 장면 · 비활성"
    assert rc.check(dict(PATIENT, subtype="TNBC")) == "HR+/HER2− 환자만"


def test_no_db(tmp_path, monkeypatch):
    monkeypatch.setenv("RECUR_DB", str(tmp_path / "none.db"))
    out = rc.run(PATIENT, {})
    assert out["data"]["status"] == "no_db" and not (tmp_path / "none.db").exists()


def test_seed_copied_when_no_local_db(tmp_path, monkeypatch):
    """local/에 DB가 없으면 git의 시작용 DB를 복사해 쓰고, 이미 있으면 덮어쓰지 않는다."""
    seed, local = tmp_path / "db" / "recurrence.db", tmp_path / "local" / "recurrence.db"
    seed.parent.mkdir()
    seed.write_bytes(b"seed")
    monkeypatch.delenv("RECUR_DB", raising=False)
    monkeypatch.setattr(rc, "SEED_DB", seed)
    monkeypatch.setattr(rc, "DEFAULT_DB", local)
    assert rc.db_path() == local and local.read_bytes() == b"seed"
    local.write_bytes(b"local")
    assert rc.db_path() == local and local.read_bytes() == b"local"
    assert [f.name for f in local.parent.iterdir()] == ["recurrence.db"]


def test_seed_db_in_repo():
    """git에 올린 시작용 DB: TCGA 가상 환자 결과 · 모델 · 고정값만 있고 가상 환자 ↔ TCGA 대응(슬라이드 ID)은 없다."""
    import sqlite3

    if not rc.SEED_DB.is_file():
        pytest.skip("시작용 DB 없음")
    con = sqlite3.connect(rc.SEED_DB)
    try:
        assert con.execute("SELECT COUNT(*) FROM results WHERE basis = 'tcga_cv'").fetchone()[0] > 0
        assert con.execute("SELECT COUNT(*) FROM results WHERE slide_id IS NOT NULL").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM slides").fetchone()[0] == 0
        assert {r[0] for r in con.execute("SELECT key FROM meta")} >= {"params", "train_patients"}
        assert con.execute("SELECT COUNT(*) FROM models").fetchone()[0] == 1
    finally:
        con.close()


@pytest.fixture
def db(tmp_path, monkeypatch):
    """params(진짜 고정값) + 작은 가짜 모델 + 기존 환자 결과 1명 + 새 환자 특징 1장 + 학습 환자 특징 1장."""
    for name in ("numpy", "pandas", "matplotlib", "sklearn", "joblib"):
        pytest.importorskip(name)
    import joblib
    import numpy as np
    from sklearn.linear_model import Ridge

    c2_report, dbm, _ = rc._code()
    if not (Path(c2_report.__file__).parents[1] / "c2_report_params.json").is_file():
        pytest.skip("c2_report_params.json 없음 (subtree pull 필요)")
    from module1_recurrence.models.scripts.c2_report_params import load

    p = load()
    genes = [g["gene"] for g in p["genes"]]
    rng = np.random.default_rng(0)
    x = rng.normal(size=(20, 1536)).astype("float32")
    model = {"score_model": Ridge().fit(x, rng.normal(size=20)), "gene_model": Ridge().fit(x, rng.normal(size=(20, len(genes)))),
             "genes": genes, "extra": None, "n_train": 20, "n_gene_train": 20}
    buf = io.BytesIO()
    joblib.dump(model, buf)

    path = tmp_path / "recurrence.db"
    con = dbm.connect(path)
    dbm.set_meta(con, "params", p)
    dbm.set_meta(con, "train_patients", ["TCGA-AA-0001"])
    dbm.put_model(con, buf.getvalue())
    dbm.put_result(con, "VH-T0005", "TCGA-AA-0001", "tcga_cv", 0.1, np.zeros(len(genes)))
    dbm.put_slide(con, "NEW-SLIDE-1", "VH-X0001", x[0], 100)
    dbm.put_slide(con, "TCGA-AA-0001-01Z-00-DX1", "VH-T0099", x[1], 100)   # 학습 환자 → 전체 모델로 계산하면 안 됨
    con.commit()
    con.close()
    monkeypatch.setenv("RECUR_DB", str(path))
    return path


def test_existing_patient(db):
    out = rc.run(PATIENT, {})
    d = out["data"]
    assert d["status"] == "ok" and d["image"].startswith("data:image/png;base64,")
    assert d["result"]["patient_status"]["kind"] == "existing"
    assert out["summary"].endswith(f"10년 원격 재발 확률 {d['result']['prob_10y_distant']:.1%}")


def test_summary_with_oncotype_agreement(db):
    """결과 정리 칸: 임상 위험 · Oncotype 검사 대상 · 결론 문장, DB에 일치 값이 있으면 같은 구간의 일치 비율."""
    _, dbm, _ = rc._code()
    con = dbm.connect(db)
    groups = {"low": {"n": 10, "rs_high": 1}, "intermediate": {"n": 10, "rs_high": 2}, "high": {"n": 10, "rs_high": 5}}
    dbm.set_meta(con, "oncotype_agreement", {"groups": groups, "n": 30, "rs_high_share": 0.27, "source": "test"})
    con.commit()
    con.close()
    rec = rc.run(PATIENT, {})["data"]["result"]
    cc = rec["conclusion"]
    assert {"level", "label", "stage"} <= set(rec["clinical_risk"]) and "ok" in rec["oncotype_eligible"]
    assert cc["headline"] and cc["text"] and len(rec["top_genes"]) >= 5
    genes = rec["genes"]   # 272개 전체, 기여 절댓값 큰 순 (화면에서 type별로 골라 보기)
    assert len(genes) == 272 and genes[0]["rank"] == 1 and genes[0]["gene"] == rec["top_genes"][0]["gene"]
    assert abs(genes[0]["contribution"]) >= abs(genes[-1]["contribution"]) and {"type", "role", "dz"} <= set(genes[0])
    if rec["oncotype_eligible"]["ok"]:
        g = groups[rec["group"]]
        k = g["rs_high"] if rec["group"] == "high" else g["n"] - g["rs_high"]
        assert cc["agreement"]["pct"] == round(100 * k / g["n"])
        # 고위험 구간은 "Oncotype 고위험 비율"(검사 대상 평균 대비), 나머지는 "맞을 확률"
        assert cc["agreement"]["label"] == ("Oncotype 고위험 비율" if rec["group"] == "high" else "Oncotype 결과와 맞을 확률")
        assert ("배" in cc["agreement"]["detail"]) == (rec["group"] == "high")


def test_discordance_only_when_clinical_and_model_disagree():
    """임상 고위험 · 모델 저위험(또는 반대)일 때만 "다른 이유" 상자: 보는 것 차이 · 처방은 Oncotype 기준 · 같은 경우 일치 비율."""
    c2_report, _, _ = rc._code()
    by = {lv: {g: {"n": 10, "rs_high": k} for g, k in (("low", 1), ("intermediate", 3), ("high", 6))} for lv in ("low", "high")}
    agree = {"by_clinical": by}
    d = c2_report.discordance({"level": "high"}, "low", agree)
    assert d["points"][0].startswith("임상 위험은 종양 크기") and "Oncotype DX 결과를 기준" in d["points"][1]
    assert "10명 중 9명(90%)" in d["points"][2] and len(d["points"]) == 3
    assert c2_report.discordance({"level": "low"}, "high", agree)["points"][2].startswith("같은 경우(임상 저위험 · 모델 고위험)")
    for level, group in (("high", "high"), ("low", "low"), (None, "low"), ("high", "intermediate")):
        assert c2_report.discordance({"level": level}, group, agree) is None


def test_figure_cached_in_db(db):
    import sqlite3

    first = rc.run(PATIENT, {})["data"]["image"]
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM figures").fetchone()[0] == 1
    assert rc.run(PATIENT, {})["data"]["image"] == first


def test_new_patient_from_db_features(db):
    out = rc.run(NEW, {})
    assert out["data"]["status"] == "ok"
    assert out["data"]["result"]["patient_status"]["kind"] == "new"
    assert "전체로 학습" in out["data"]["result"]["basis"]


def test_training_slide_never_uses_full_model(db):
    out = rc.run(dict(NEW, id="VH-T0099", chart_ref="VH-T0099"), {})
    assert out["data"]["status"] == "need_slide"


def test_unknown_patient_needs_slide(db):
    d = rc.run(dict(NEW, id="VH-X0002", chart_ref="VH-X0002"), {})["data"]
    assert d["status"] == "need_slide" and d["patient_status"]["kind"] == "need_slide"
    assert isinstance(d["extract_ready"], bool)


def test_bad_slide_input_rejected(db, tmp_path):
    with pytest.raises(ValueError, match="형식"):
        rc.run(NEW, {}, {"slide": str(tmp_path / "x.txt")})
    with pytest.raises(ValueError, match="없음"):
        rc.run(NEW, {}, {"slide": str(tmp_path / "missing.svs")})

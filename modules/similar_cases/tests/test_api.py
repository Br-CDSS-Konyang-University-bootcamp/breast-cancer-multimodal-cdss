"""The result JSON matches the schema and the card shows the warning (tiny made-up DB, no files)."""
import json
from pathlib import Path

import jsonschema
import pytest
import numpy as np
import pandas as pd

from retrieval.api import DB, find_similar, query_from_confirmed, query_vector, render_card
from retrieval.db import l2

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "schemas" / "similar_patients.schema.json")
                    .read_text(encoding="utf-8"))


def tiny_db():
    n = 6
    pts = pd.DataFrame({
        "pid": [f"TCGA-XX-000{i}" for i in range(n)], "tss": ["XX", "XX", "YY", "YY", "ZZ", "ZZ"],
        "subtype": ["HR+/HER2-"] * 5 + ["TNBC"], "pt_group": ["T2"] * 6, "pn_group": ["N1"] * 6,
        "pt": ["T2"] * 6, "pn": ["N1a"] * 6, "stage": ["Stage IIB"] * 6,
        "histology": ["Infiltrating Ductal Carcinoma"] * 4 + ["Infiltrating Lobular Carcinoma"] * 2,
        "menopause": ["Post"] * 6, "meno_group": ["post"] * 6, "age": [50, 61, 55, 70, 45, 52],
        "adjuvant": ["cyclophosphamide + doxorubicin → paclitaxel", "tamoxifen", np.nan, "letrozole", "x", "y"],
        "adj_chemo": [1, 0, 0, 0, 1, 1], "adj_hormone": [0, 1, 0, 1, 0, 0], "adj_her2": [0] * 6,
        "radiation": [1, 0, 0, 1, 0, 0], "later": [np.nan, np.nan, "capecitabine", np.nan, np.nan, np.nan],
        "event": [0, 0, 1, 0, 0, 1], "pfi_days": [2000, 1500, 700, 3000, 900, 400],
        "os_status": ["0:LIVING"] * 5 + ["1:DECEASED"], "filename": [f"s{i}.svs" for i in range(n)],
    })
    vecs = l2(np.random.default_rng(0).normal(size=(n, 8)).astype(np.float32))
    return DB(Path("db/test"), pts, {"vec_matched": vecs})


def test_result_follows_schema_and_excludes_hospital():
    db = tiny_db()
    q = {"patient_ref": "new", "subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1",
         "histology": "Infiltrating Ductal Carcinoma", "age": 52, "meno_group": "post"}
    res = find_similar(db, q, db.emb["vec_matched"][0], k=3, exclude_tss=["XX"])
    jsonschema.validate(res, SCHEMA)
    assert all(n["source"]["hospital_code"] != "XX" for n in res["neighbors"])
    assert all(n["clinical"]["subtype"] == "HR+/HER2-" for n in res["neighbors"])
    assert res["summary"]["neighbors"] == 3 and "rate" not in json.dumps(res["summary"])


def test_no_slide_and_missing_stage_use_clinical_order():
    db = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": None, "pn_group": "N1", "age": 60, "meno_group": "post"}
    res = find_similar(db, q, None, k=2)
    jsonschema.validate(res, SCHEMA)
    assert res["query"]["embedding"] is None and "pt_group" in res["query"]["relaxed"]
    assert [n["similarity"] for n in res["neighbors"]] == [None, None]
    assert res["neighbors"][0]["clinical"]["age"] == 61  # closest age first
    assert "임상 조건" in render_card(res)


def test_query_from_confirmed_state():
    cs = {"patient_ref": "VC-1", "items": {
        "subtype": {"confirmed": "TNBC"}, "stage.t": {"confirmed": "T2"},
        "stage.positive_ln_count": {"confirmed": 4}, "age_at_index": {"confirmed": 48},
        "menopausal_status": {"confirmed": "premenopausal"}}}
    q = query_from_confirmed(cs)
    assert q == {"patient_ref": "VC-1", "subtype": "TNBC", "pt_group": "T2", "pn_group": "N2+",
                 "node": None, "age": 48, "meno_group": "pre", "disease": None, "phase": None}
    assert query_from_confirmed({"items": {"subtype": {"confirmed": "TNBC"}, "stage.n": {"confirmed": "negative"}}})["pn_group"] == "N0"


def test_center_query_matches_db(tmp_path):
    """A DB patient centred with its hospital's slides gets back the DB's vec_center5."""
    rng = np.random.default_rng(1)
    raw = l2(rng.normal(size=(6, 8)))
    mu, sd = raw.mean(0), raw.std(0) + 1e-6
    np.savez(tmp_path / "debias_proj.npz", mu=mu, sd=sd)
    db = tiny_db()
    db.path = tmp_path
    z = (raw - mu) / sd
    hosp = db.pts.tss.to_numpy()
    want = z[0] - z[hosp == "XX"].mean(0) * (2 / (2 + 5))
    got = query_vector(db, raw[0], "vec_center5", site_raws=list(raw[hosp == "XX"]))
    assert np.allclose(got, want / np.sqrt((want ** 2).sum()), atol=1e-5)


def test_he_age_rank_mixes_similarity_and_age():
    db = tiny_db()
    V = db.emb["vec_matched"]
    q = {"subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1", "age": 70}
    he = find_similar(db, q, V[0], k=5, embedding="vec_matched", rank="he")
    both = find_similar(db, q, V[0], k=5, embedding="vec_matched")
    sims = (V[:5] * V[0][None, :]).sum(1)
    dage = np.abs(np.array([50, 61, 55, 70, 45]) - 70)
    score = pd.Series(-sims).rank().to_numpy() + pd.Series(dage).rank().to_numpy()
    want = [f"TCGA-XX-000{i}" for i in np.argsort(score, kind="stable")]
    assert [n["patient_ref"] for n in both["neighbors"]] == want
    assert [n["patient_ref"] for n in he["neighbors"]][0] == "TCGA-XX-0000"


def test_pool_summary_and_record_notes():
    db = tiny_db()
    db.pts["drugs"] = ["cyclophosphamide", "unknown", "", "letrozole", "x", "y"]
    q = {"subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1", "age": 60}
    res = find_similar(db, q, None, k=5)
    jsonschema.validate(res, SCHEMA)
    assert res["pool_summary"]["patients"] == 5 and res["pool_summary"]["recurrence"] == 1
    notes = {n["patient_ref"]: n["notes"] for n in res["neighbors"]}
    assert any("미상" in x for x in notes["TCGA-XX-0001"])
    assert any("1년 안 약 기록 없음" in x for x in notes["TCGA-XX-0002"])
    assert "같은 조건 환자 전체" in render_card(res)


def test_subtype_treatment_mismatch_notes():
    import pandas as pd
    from retrieval.api import _notes

    def row(sub, hormone, her2, adjuvant="x"):
        return pd.Series({"subtype": sub, "adj_hormone": hormone, "adj_her2": her2, "adjuvant": adjuvant,
                          "drugs": adjuvant, "pfi_days": 3000, "event": False})

    assert any("HR 양성인데" in x for x in _notes(row("HR+/HER2-", False, False)))
    assert any("HER2 음성인데" in x for x in _notes(row("HR+/HER2-", True, True)))
    assert any("HR 음성인데" in x for x in _notes(row("TNBC", True, False)))
    assert _notes(row("HR+/HER2+", True, True)) == [] and _notes(row("HR-/HER2+", False, True)) == []
    # 약 기록이 아예 없으면 "약 기록 없음" 하나만 (호르몬 경고를 겹쳐 띄우지 않음)
    assert _notes(row("HR+/HER2-", False, False, adjuvant=None)) == ["진단 후 1년 안 약 기록 없음"]


def test_card_has_warning_and_relaxed_note():
    db = tiny_db()
    q = {"subtype": "TNBC", "pt_group": "T2", "pn_group": "N1"}
    res = find_similar(db, q, db.emb["vec_matched"][5], k=1, exclude_pids=["TCGA-XX-0005"])
    card = render_card(res)
    assert "과거 사례" in card and "치료 권고가 아닙니다" in card
    assert res["neighbors"] == [] or res["neighbors"][0]["clinical"]["subtype"] == "TNBC"


def test_clinical_group_plan_d():
    from retrieval.api import clinical_group
    assert clinical_group("HR-/HER2+", "N2+", 40)[0] == "HER2+ · N+"
    assert clinical_group("HR+/HER2-", "N0", 70)[0] == "HR+/HER2- · N0 · 65세 이상"
    assert clinical_group("HR+/HER2-", "N1", None)[0] == "HR+/HER2- · N+ · 나이 미상"
    assert clinical_group("TNBC", None, 50)[0] == "TNBC · 림프절 미상"


def test_group_counts_use_search_exclusions():
    db = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1", "age": 60}
    res = find_similar(db, q, None, k=3, exclude_pids=["TCGA-XX-0000"])
    jsonschema.validate(res, SCHEMA)
    g = res["group"]
    # HR+/HER2- N+ under 65: ages 50, 61, 55, 45 minus the excluded patient (50) -> 3
    assert g["name"] == "HR+/HER2- · N+ · 65세 미만" and g["patients"] == 3
    assert "이 환자의 군" in render_card(res)


def test_positive_nodes_without_count_and_context_notes():
    from retrieval.api import clinical_group, query_from_confirmed
    cs = {"patient_ref": "X", "items": {"subtype": {"confirmed": "HR+/HER2-"}, "stage.t": {"confirmed": "T2"},
                                        "stage.n": {"confirmed": "positive"},
                                        "stage.positive_ln_count": {"confirmed": "not_recorded"},
                                        "age_at_index": {"confirmed": 70},
                                        "setting.disease": {"confirmed": "metastatic"}}}
    q = query_from_confirmed(cs)
    assert q["pn_group"] is None and q["node"] == "N+"
    assert clinical_group(q["subtype"], q["pn_group"], q["age"], q["node"])[0] == "HR+/HER2- · N+ · 65세 이상"
    res = find_similar(tiny_db(), q, None, k=3)
    jsonschema.validate(res, SCHEMA)
    assert any("전이 환자" in x for x in res["context_notes"]) and "전이 환자" in render_card(res)


def test_rank_label_survives_neighbour_loop():
    db = tiny_db()
    q = {"subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1", "age": 60}
    res = find_similar(db, q, db.emb["vec_matched"][0], k=3, exclude_pids=["TCGA-XX-0000"])
    assert res["query"]["rank"] == "he_age" and [n["rank"] for n in res["neighbors"]] == [1, 2, 3]


def _write_h5(path, tumor_ratio, n_cells, d=8, seed=1):
    h5py = pytest.importorskip("h5py")
    rng = np.random.default_rng(seed)
    with h5py.File(path, "w") as f:
        f["features"] = rng.normal(size=(len(n_cells), d)).astype(np.float32)
        f["tumor_ratio"] = np.asarray(tumor_ratio, np.float32)
        f["n_cells"] = np.asarray(n_cells, np.int64)
    return path


def test_embed_h5_falls_back_to_all_tiles(tmp_path):
    from retrieval.api import embed_h5, embed_h5_info, site_vectors
    good = _write_h5(tmp_path / "good.h5", [0.9, 0.8, 0.1], [100, 100, 100])
    bad = _write_h5(tmp_path / "bad.h5", [0.05, 0.1, 0.0], [100, 100, 100])  # no tile with >= 50 tumour nuclei
    g = embed_h5_info(good)
    assert g["tiles"] == "matched" and g["n_tiles"] >= 1
    b = embed_h5_info(bad)
    assert b["tiles"] == "all" and b["n_tiles"] == 3
    assert abs(float((b["vector"] ** 2).sum()) - 1) < 1e-5
    with pytest.raises(ValueError):
        embed_h5(bad, fallback=False)
    assert len(site_vectors([good, bad], tiles="matched")) == 1  # same kind of tiles as the query only
    assert len(site_vectors([good, bad], tiles="all")) == 2


def test_all_tile_fallback_is_shown():
    db = tiny_db()
    q = {"patient_ref": "new", "subtype": "HR+/HER2-", "pt_group": "T2", "pn_group": "N1", "age": 52,
         "slide_tiles": "all"}
    res = find_similar(db, q, db.emb["vec_matched"][0], k=3)
    jsonschema.validate(res, SCHEMA)
    assert res["query"]["slide_tiles"] == "all"
    assert any("조직 전체 타일" in x for x in res["context_notes"])
    assert "조직 전체 타일" in render_card(res)
    plain = find_similar(db, {**q, "slide_tiles": "matched"}, db.emb["vec_matched"][0], k=3)
    assert plain["query"]["slide_tiles"] == "matched" and not plain["context_notes"]
    no_slide = find_similar(db, q, None, k=3)
    assert no_slide["query"]["slide_tiles"] is None and not no_slide["context_notes"]

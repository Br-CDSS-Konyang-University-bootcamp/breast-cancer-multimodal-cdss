"""The local search DB (db/hoptimus_v7, not in git) loads and answers a search. Skipped when the DB is not copied yet."""
import json
from pathlib import Path

import jsonschema
import pytest

from retrieval.api import find_similar, load, query_from_confirmed, query_from_db, render_card

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (ROOT / "db" / "hoptimus_v7" / "embeddings.npz").is_file(),
                                reason="search DB not copied (README 0)")
SCHEMA = json.loads((ROOT / "schemas" / "similar_patients.schema.json").read_text(encoding="utf-8"))


def test_db_loads():
    db = load(ROOT / "db" / "hoptimus_v7")
    assert len(db.pts) == 673
    assert db.default_embedding() == "vec_center5"
    assert db.emb["vec_center5"].shape == (673, 1536)


def test_search_db_patient():
    db = load(ROOT / "db" / "hoptimus_v7")
    pid = db.pts.pid.iloc[0]
    q, vec, tss = query_from_db(db, pid)
    res = find_similar(db, q, vec, exclude_pids=[pid], exclude_tss=[tss])
    jsonschema.validate(res, SCHEMA)
    assert pid not in [n["patient_ref"] for n in res["neighbors"]]
    assert render_card(res)


def test_search_example_confirmed_state():
    db = load(ROOT / "db" / "hoptimus_v7")
    cs = json.loads((ROOT / "examples" / "confirmed_state_example.json").read_text(encoding="utf-8"))
    res = find_similar(db, query_from_confirmed(cs), None)
    jsonschema.validate(res, SCHEMA)
    assert res["neighbors"]

"""Search the 4-B DB and print the patient card / save the JSON.

Usage:
    # a DB patient as a stand-in new patient (its own hospital is excluded, like a new hospital)
    python scripts/query.py --pid TCGA-A2-A04T [--k 5] [--embedding vec_matched] [--json out.json]
    # team confirmed_state (screen 1) + optional slide and other slides of the same hospital
    python scripts/query.py --confirmed v1.json [--h5 new.h5 [--site-h5 a.h5 b.h5 ...]] [--purity 0.8]
    # a new slide + clinical values by hand
    python scripts/query.py --h5 new.h5 --subtype TNBC --pt T2 --pn N0
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, "reconfigure"):  # Korean Windows consoles default to cp949
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from retrieval.api import (embed_h5_info, find_similar, load, query_from_confirmed, query_from_db,  # noqa: E402
                           query_vector, render_card, site_vectors)

ap = argparse.ArgumentParser()
ap.add_argument("--db", type=Path, default=HERE / "db" / "hoptimus_v7")
ap.add_argument("--pid")
ap.add_argument("--confirmed", type=Path, help="team confirmed_state JSON")
ap.add_argument("--h5", type=Path)
ap.add_argument("--site-h5", type=Path, nargs="*", default=[], help="other slides of the same hospital (centring)")
ap.add_argument("--subtype")
ap.add_argument("--pt", help="pT group: T1, T2, T3+")
ap.add_argument("--pn", help="pN group: N0, N1, N2+")
ap.add_argument("--purity", type=float)
ap.add_argument("--embedding", help="vec_center5 (default) or vec_matched")
ap.add_argument("--k", type=int, default=10)
ap.add_argument("--json", type=Path)
a = ap.parse_args()

db = load(a.db)
if a.pid:
    q, vec, tss = query_from_db(db, a.pid, a.embedding)
    res = find_similar(db, q, vec, a.k, a.embedding, exclude_pids=[a.pid], exclude_tss=[tss])
else:
    if a.confirmed:
        q = query_from_confirmed(json.loads(a.confirmed.read_text(encoding="utf-8")))
    else:
        q = {"subtype": a.subtype, "pt_group": a.pt, "pn_group": a.pn}
    vec = None
    if a.h5:
        info = embed_h5_info(a.h5, a.purity)
        q["slide_tiles"] = info["tiles"]
        vec = query_vector(db, info["vector"], a.embedding, site_vectors(a.site_h5, a.purity, info["tiles"]))
    res = find_similar(db, q, vec, a.k, a.embedding)
print(render_card(res))
if a.json:
    a.json.parent.mkdir(parents=True, exist_ok=True)
    a.json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nsaved {a.json}")

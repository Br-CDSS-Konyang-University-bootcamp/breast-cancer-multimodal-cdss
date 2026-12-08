"""Build the 4-B embedding DB from the team's H-optimus-0 features (run on the GPU server).

Usage:
    python scripts/build_db.py --team ~/team_project_final/data/sj/tcga --out db/hoptimus_v2

Reads <team>/features/*.h5 and <team>/rna_purity.csv (read only), and cohort/pool.csv,
cohort/cohort.csv here.
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from retrieval import db  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--team", type=Path, required=True, help="team folder with features/ and rna_purity.csv")
    ap.add_argument("--out", type=Path, default=HERE / "db" / "hoptimus_v3")
    ap.add_argument("--purity", type=Path, help="RNA-section tumour %% file (default: <team>/rna_purity.csv); "
                    "~/tcga4b/hopt/rna_purity.csv covers all 684 pool patients")
    ap.add_argument("--extra-features", type=Path, nargs="*", default=[],
                    help="more feature folders, e.g. ~/tcga4b/hopt/features (HER2+ / TNBC)")
    a = ap.parse_args()

    team = a.team.expanduser()
    purity = (a.purity or team / "rna_purity.csv").expanduser()
    dirs = [team / "features"] + [d.expanduser() for d in a.extra_features]
    pts, emb = db.build(HERE / "cohort" / "pool.csv", dirs, HERE / "cohort" / "cohort.csv", purity)
    db.save(a.out, pts, emb)
    print(f"DB: {len(pts)} patients, dim {emb['vec_tumor'].shape[1]} -> {a.out}")
    print(pts.groupby("subtype").agg(n=("pid", "size"), events=("event", "sum")).to_string())
    for m in db.MODES:
        n = sorted(emb[f"n_{m}"])
        print(f"tiles per patient ({m}): median {n[len(n) // 2]}, min {n[0]}")
    print(f"RNA purity known for {int(pts.purity.notna().sum())} of {len(pts)} (others use {db.DEFAULT_PURITY:.0%})")


if __name__ == "__main__":
    main()

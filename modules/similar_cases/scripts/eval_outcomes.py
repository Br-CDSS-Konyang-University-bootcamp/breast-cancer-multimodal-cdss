"""Does the search find patients whose treatment, course and tumour biology match? (pilot §5, §7)

Usage:
    python scripts/eval_outcomes.py --db db/hoptimus_v5 [--k 5] [--vec vec_matched ...]
                                    [--filters full pn subtype] [--boot 1000] [--tag _x]

Hospital-grouped 5-fold: each test patient searches only patients from other hospitals.
For each method the neighbours' values predict the query's own value:
  same histology        share of neighbours with the query's histology (ductal / lobular / other)
  chemo / hormone AUC   share of neighbours who got first-year chemo / hormone -> query got it?
  recurrence C-index    share of neighbours with a PFI event as risk -> query's PFI time and event
  proliferation rho     neighbours' mean RNA proliferation score vs the query's (Spearman)
"filter + random" uses all filtered candidates (expected value of a random draw).

--filters: filter sets to compare (full = subtype + pT + pN, pn = subtype + pN, subtype = subtype only).
--boot N: 95% bootstrap intervals by resampling query patients (neighbours stay as found), and the
          paired difference of every method against "[full] filter + random" on the same resample.
No numpy matrix multiply is used, so it also runs on the laptop.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "scripts"))

from retrieval import db as dbm  # noqa: E402
from retrieval.search import FILTER_SETS, candidates, search  # noqa: E402
from sample_cohort import split_by_tss  # noqa: E402

METRICS = ["same histology", "chemo AUC", "hormone AUC", "recurrence C-index", "proliferation rho"]
REFERENCE = "[full] filter + random"      # mean of all filtered candidates
RANDOM_K = "[full] filter + random 5"     # k drawn at random from them: same number of neighbours as H&E rows


def auc(score, label) -> float:
    """Mann-Whitney AUC; ties count half."""
    s, y = np.asarray(score, float), np.asarray(label, int)
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    gt = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return float(gt / (len(pos) * len(neg)))


def c_index(risk, time, event) -> float:
    """Harrell's C: among comparable pairs, the earlier event should have the higher risk."""
    r, t, e = (np.asarray(x, float) for x in (risk, time, event))
    num = den = 0.0
    for i in np.flatnonzero(e == 1):
        later = t > t[i]
        den += later.sum()
        num += (r[i] > r[later]).sum() + 0.5 * (r[i] == r[later]).sum()
    return float(num / den) if den else float("nan")


def spearman(a, b) -> float:
    # numpy first: Series with different index labels would be matched by label, not position
    a, b = pd.Series(np.asarray(a, float)), pd.Series(np.asarray(b, float))
    ok = a.notna() & b.notna()
    a, b = a[ok].rank(), b[ok].rank()
    a, b = a - a.mean(), b - b.mean()
    den = np.sqrt((a ** 2).sum() * (b ** 2).sum())
    return float((a * b).sum() / den) if den else float("nan")


def score_all(p: dict, q: dict) -> dict:
    """All metrics for prediction arrays p and truth arrays q (same order)."""
    return {"same histology": float(np.nanmean(p["hist"])),
            "chemo AUC": auc(p["chemo"], q["chemo"]),
            "hormone AUC": auc(p["hormone"], q["hormone"]),
            "recurrence C-index": c_index(p["event"], q["time"], q["event"]),
            "proliferation rho": spearman(p["prolif"], q["prolif"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=HERE / "db" / "hoptimus_v5")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--vec", nargs="+", default=["vec_matched"],
                    help="embedding names; each gets a filter + H&E row per filter set (H&E only for the first)")
    ap.add_argument("--filters", nargs="+", default=["full"], choices=list(FILTER_SETS))
    ap.add_argument("--boot", type=int, default=0, help="bootstrap resamples for 95%% intervals (0 = none)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tag", default="", help="suffix for the saved csv")
    a = ap.parse_args()

    pts, emb = dbm.load(a.db)
    rna = pd.read_csv(HERE / "cohort" / "rna_scores.csv").set_index("pid")
    pts["prolif"] = pts.pid.map(rna.proliferation_gs)
    pts["histg"] = pts.histology.map(lambda v: "ductal" if str(v).startswith("Infiltrating Ductal")
                                     else "lobular" if str(v).startswith("Infiltrating Lobular") else "other")
    folds = split_by_tss(pts, a.seed, {str(i): 0.2 for i in range(5)}).astype(int).to_numpy()

    methods = {}  # name -> (embedding name or None, use_filter, filter list)
    for fs in dict.fromkeys(["full"] + a.filters):  # full first: it is the reference
        methods[f"[{fs}] filter + random"] = (None, True, FILTER_SETS[fs])
        if fs == "full":
            methods[RANDOM_K] = ("random", True, FILTER_SETS[fs])
        for v in a.vec:
            methods[f"[{fs}] filter + H&E ({v.removeprefix('vec_')})"] = (v, True, FILTER_SETS[fs])
    methods[f"H&E only ({a.vec[0].removeprefix('vec_')})"] = (a.vec[0], False, None)

    def vectors(name, qi):
        """Learned embeddings have one matrix per fold (model trained without that fold's hospitals)."""
        per_fold = f"{name}__fold{folds[qi]}"
        return emb[per_fold] if per_fold in emb else emb[name]

    truth = {"chemo": pts.adj_chemo.to_numpy(), "hormone": pts.adj_hormone.to_numpy(),
             "time": pts.pfi_days.to_numpy(float), "event": pts.event.to_numpy(), "prolif": pts.prolif.to_numpy()}
    preds, used_n = {}, {}
    draw = np.random.default_rng(a.seed + 1)
    for name, (v, use_filter, flt) in methods.items():
        p = {"chemo": [], "hormone": [], "event": [], "prolif": [], "hist": []}
        sizes = []
        for qi in range(len(pts)):
            q = pts.iloc[qi]
            allowed = folds != folds[qi]
            if v is None or v == "random":
                mask, _ = candidates(pts, q, a.k, allowed, flt)
                nb = np.flatnonzero(mask)
                if v == "random":
                    nb = draw.choice(nb, min(a.k, len(nb)), replace=False)
            else:
                V = vectors(v, qi)
                nb, _ = search(pts, V, q, V[qi], a.k, allowed, use_filter, flt)
                if use_filter:
                    sizes.append(int(candidates(pts, q, a.k, allowed, flt)[0].sum()))
            n = pts.iloc[nb]
            p["chemo"].append(n.adj_chemo.mean())
            p["hormone"].append(n.adj_hormone.mean())
            p["event"].append(n.event.mean())
            p["prolif"].append(n.prolif.mean())
            p["hist"].append((n.histg == q.histg).mean())
        preds[name] = {k: np.asarray(x, float) for k, x in p.items()}
        used_n[name] = int(np.median(sizes)) if sizes else None

    groups = {"all": np.arange(len(pts))}
    if pts.subtype.nunique() > 1:
        sub = pts.subtype.replace({"HR+/HER2+": "HER2+", "HR-/HER2+": "HER2+"})
        for s in ["HR+/HER2-", "TNBC", "HER2+"]:
            groups[s] = np.flatnonzero((sub == s).to_numpy())

    rng = np.random.default_rng(a.seed)
    rows = []
    for g, idx in groups.items():
        sel = lambda d, ii: {k: x[ii] for k, x in d.items()}  # noqa: E731
        point = {m: score_all(sel(preds[m], idx), sel(truth, idx)) for m in methods}
        boots = {m: [] for m in methods}
        for _ in range(a.boot):
            ii = idx[rng.integers(0, len(idx), len(idx))]
            t = sel(truth, ii)
            for m in methods:
                boots[m].append(score_all(sel(preds[m], ii), t))
        for m in methods:
            row = {"queries": g, "method": m, "n": len(idx), "events": int(truth["event"][idx].sum()),
                   "median candidates": used_n[m]}
            for k in METRICS:
                row[k] = point[m][k]
                if a.boot:
                    vals = np.array([b[k] for b in boots[m]], float)
                    row[f"{k} lo"], row[f"{k} hi"] = np.nanpercentile(vals, [2.5, 97.5])
                    for ref, tag in [(REFERENCE, "diff"), (RANDOM_K, "diff5")]:
                        diff = vals - np.array([b[k] for b in boots[ref]], float)
                        row[f"{k} {tag} lo"], row[f"{k} {tag} hi"] = np.nanpercentile(diff, [2.5, 97.5])
            rows.append(row)
    res = pd.DataFrame(rows)

    print(f"DB {len(pts)} patients ({', '.join(f'{s} {n}' for s, n in pts.subtype.value_counts().items())}), "
          f"events {int(pts.event.sum())}, k={a.k}, hospital-grouped 5-fold"
          + (f", bootstrap {a.boot}" if a.boot else ""))
    for g, part in res.groupby("queries", sort=False):
        print(f"\n[{g}] queries {int(part.n.iloc[0])}, events {int(part.events.iloc[0])}")
        show = part[["method", "median candidates"]].copy()
        for k in METRICS:
            if a.boot:
                show[k] = [f"{r[k]:.3f} [{r[k + ' lo']:.2f},{r[k + ' hi']:.2f}]"
                           + ("*" if r[k + " diff lo"] > 0 or r[k + " diff hi"] < 0 else "")
                           + ("†" if r[k + " diff5 lo"] > 0 or r[k + " diff5 hi"] < 0 else "")
                           for _, r in part.iterrows()]
            else:
                show[k] = part[k].round(3)
        print(show.to_string(index=False))
    if a.boot:
        print(f"\n[lo,hi] = 95% bootstrap interval; * = paired difference vs '{REFERENCE}' excludes 0; "
              f"† = vs '{RANDOM_K}' (one random draw of k)")
    res.to_csv(a.db / f"eval_outcomes_k{a.k}{a.tag}.csv", index=False)


if __name__ == "__main__":
    main()

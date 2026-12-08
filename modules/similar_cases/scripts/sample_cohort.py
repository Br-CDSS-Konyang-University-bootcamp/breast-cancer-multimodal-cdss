"""Pick the 4-B study cohort from the candidate pool and split it by hospital (TSS).

Usage:
    python scripts/sample_cohort.py [--n 400] [--seed 42]

Rules (kickoff deck, slide "코호트 선정"):
1. Keep every patient in the small subtypes (TNBC, HR+/HER2+, HR-/HER2+).
2. Keep every patient with a PFS event (recurrence/progression), whatever the subtype.
3. Fill the rest with HR+/HER2- patients without an event, chosen at random (fixed seed).
4. Split train/val/test by tissue source site (TSS), so one hospital's slides never sit in
   two splits (Howard et al., Nat Commun 2021). Target 70/15/15 of patients, and spread
   events and subtypes as evenly as the hospital groups allow.

Writes, next to the pool:
    cohort/cohort.csv              one row per chosen patient, with its split
    cohort/gdc_manifest_4b.txt     gdc-client manifest for one diagnostic slide per patient
    cohort/cohort_summary.txt      counts per split, subtype, events, and download size
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1] / "cohort"
SMALL_SUBTYPES = {"TNBC", "HR+/HER2+", "HR-/HER2+"}
SPLITS = {"train": 0.70, "val": 0.15, "test": 0.15}


def choose(pool: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    must = pool[pool.subtype.isin(SMALL_SUBTYPES) | (pool.event == 1)]
    if n < len(must):
        raise SystemExit(f"--n {n} is smaller than the {len(must)} patients that must be kept")
    rest = pool.drop(must.index)
    fill = rest.sample(n=min(n - len(must), len(rest)), random_state=seed)
    out = pd.concat([must.assign(reason="small subtype or event"), fill.assign(reason="random fill")])
    out.loc[out.subtype.isin(SMALL_SUBTYPES), "reason"] = "small subtype"
    out.loc[~out.subtype.isin(SMALL_SUBTYPES) & (out.event == 1), "reason"] = "event"
    return out.sort_values("pid").reset_index(drop=True)


def split_by_tss(df: pd.DataFrame, seed: int, splits: dict | None = None) -> pd.Series:
    """Greedy group assignment: biggest hospitals first, each to the split furthest below target.

    The deficit counts patients, events, and each small subtype, so the small groups and the
    events do not all land in train by chance.
    """
    SPLITS = splits or globals()["SPLITS"]
    rng = np.random.default_rng(seed)
    keys = ["n", "event"] + sorted(SMALL_SUBTYPES)
    groups = []
    for tss, g in df.groupby("tss"):
        row = {"tss": tss, "n": len(g), "event": int(g.event.sum())}
        for s in SMALL_SUBTYPES:
            row[s] = int((g.subtype == s).sum())
        groups.append(row)
    groups = pd.DataFrame(groups)
    groups["tie"] = rng.random(len(groups))
    groups = groups.sort_values(["n", "event", "tie"], ascending=False)

    total = groups[keys].sum()
    have = {s: pd.Series(0.0, index=keys) for s in SPLITS}
    assign = {}
    for _, g in groups.iterrows():
        def need(s):
            target = total * SPLITS[s]
            gap = (target - have[s]) / total.replace(0, 1)
            return gap["n"] * 2 + gap.drop("n").sum()  # patients count double
        best = max(SPLITS, key=need)
        assign[g.tss] = best
        have[best] += g[keys].astype(float)
    return df.tss.map(assign)


def summary(df: pd.DataFrame) -> str:
    lines = []
    t = pd.crosstab(df.subtype, df.split, margins=True, margins_name="total")
    e = pd.crosstab(df.subtype, df.split, values=df.event, aggfunc="sum", margins=True, margins_name="total")
    lines += ["patients by subtype and split", t.to_string(), "", "PFS events by subtype and split",
              e.fillna(0).astype(int).to_string(), ""]
    f = df.groupby("fold").agg(patients=("pid", "size"), events=("event", "sum"), hospitals=("tss", "nunique"))
    lines += ["5 hospital-grouped folds", f.to_string(), ""]
    lines.append("hospitals (TSS) per split: " + ", ".join(
        f"{s} {df[df.split == s].tss.nunique()}" for s in SPLITS))
    lines.append("why chosen: " + ", ".join(f"{k} {v}" for k, v in df.reason.value_counts().items()))
    gb = df["size"].astype(float) / 1e9
    lines.append(f"download: {len(df)} slides, {gb.sum():.0f} GB total, mean {gb.mean():.2f} GB, max {gb.max():.2f} GB")
    for s in SPLITS:
        lines.append(f"  {s}: {gb[df.split == s].sum():.0f} GB")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", type=Path, default=HERE / "pool.csv")
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    pool = pd.read_csv(a.pool, dtype={"pid": str, "tss": str})
    df = choose(pool, a.n, a.seed)
    df["split"] = split_by_tss(df, a.seed)
    # Events sit mostly in a few big hospitals, so one 15% test split holds few events.
    # 5 hospital-grouped folds let every patient be tested once (use for C-index / precision@k).
    df["fold"] = split_by_tss(df, a.seed, {f"{i}": 0.2 for i in range(5)}).astype(int)
    for c in ("split", "fold"):
        assert df.groupby("tss")[c].nunique().max() == 1, f"a hospital landed in two {c}s"

    df.to_csv(HERE / "cohort.csv", index=False)
    man = df.rename(columns={"file_id": "id"})[["id", "filename", "md5", "size", "state"]].copy()
    man["size"] = man["size"].astype(float).astype("int64")
    man.to_csv(HERE / "gdc_manifest_4b.txt", sep="\t", index=False)
    text = f"n={a.n} seed={a.seed}\n\n" + summary(df)
    (HERE / "cohort_summary.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

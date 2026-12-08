"""Build the 4-B candidate pool from the team's TCGA-BRCA files.

Usage:
    python scripts/build_pool.py <team_repo_root> [--out cohort/pool.csv]

<team_repo_root> is the prescription_model_breast_cancer checkout (latest mainN).
Receptor status and subtype come from the team's own code (A's TCGA receptor
converter + B's judge functions), so 4-B uses the same subtype as the rest of the team.

Filters, in order (same as the kickoff deck):
    merged patients -> has diagnostic slide -> female -> no neoadjuvant
    -> subtype known (B rules) -> has OS -> has drug record -> has PFS status
"""
import argparse
import importlib.util
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retrieval.treatment import summarise  # noqa: E402


def load_team_rules(root: Path):
    sys.path.insert(0, str(root))
    from src.input.script.tcga.tcga_to_patient_state import receptors  # noqa: E402

    spec = importlib.util.spec_from_file_location(
        "bm", root / "src" / "biomarker" / "BM1_ER,PR,HER2,Ki_67,subtype.py"
    )
    bm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bm)
    return receptors, bm


def t_group(v: str) -> str:
    """pT -> T1 / T2 / T3+ (same groups as the pilot); TX or blank -> unknown."""
    v = (v or "").upper()
    if v.startswith("T1"):
        return "T1"
    if v.startswith("T2"):
        return "T2"
    if v.startswith(("T3", "T4")):
        return "T3+"
    return "unknown"


def n_group(v: str) -> str:
    """pN -> N0 / N1 / N2+; isolated tumour cells N0(i+) and N0(mol+) count as N0."""
    v = (v or "").upper()
    if v.startswith("N0"):
        return "N0"
    if v.startswith("N1"):
        return "N1"
    if v.startswith(("N2", "N3")):
        return "N2+"
    return "unknown"


def meno_group(v: str) -> str:
    v = (v or "").lower()
    for key in ("pre", "peri", "post"):
        if v.startswith(key):
            return key
    return "unknown"


def status(rec):
    return rec["status"] if isinstance(rec, dict) else getattr(rec, "status", None)


def build(root: Path) -> tuple[pd.DataFrame, list[tuple[str, int]]]:
    receptors, bm = load_team_rules(root)
    m = pd.read_csv(root / "data/tcga_brca/merged/tcga_brca_merged.csv", dtype=str, low_memory=False)
    slides = pd.read_csv(root / "data/metadata/slides_files.csv", dtype=str)

    rows = []
    for _, r in m.iterrows():  # team code reads rows both as r.col and r["col"]
        rec = receptors(r)
        er = status(bm.judge_er(rec["er_percent"]))
        pr = status(bm.judge_pr(rec["pr_percent"]))
        h2 = status(bm.judge_her2(rec["her2_ihc"], rec["her2_ish"]))
        rows.append({"pid": r.patient_id, "er": er, "pr": pr, "her2": h2, "subtype": bm.subtype_of(er, pr, h2)})
    rec_df = pd.DataFrame(rows)

    def col(c):
        return m[c].fillna("").str.strip()

    d = pd.DataFrame({
        "pid": col("patient_id"),
        "sex": col("gdc_gender"),
        "neo": col("gdc_history_neoadjuvant_treatment"),
        "drugs": col("drug_names"),
        "os_months": col("cbio_OS_MONTHS"),
        "os_status": col("cbio_OS_STATUS"),
        "pfs_months": col("cbio_PFS_MONTHS") if "cbio_PFS_MONTHS" in m else "",
        "pfs_status": col("cbio_PFS_STATUS"),
        "tss": col("cbio_sample_TISSUE_SOURCE_SITE_CODE"),
        # search filters (values the H&E does not show; pilot 2026-11-10 §6-4) and card fields
        "age": col("gdc_age_at_diagnosis"),
        "menopause": col("gdc_menopause_status"),
        "pt": col("gdc_ajcc_tumor_pathologic_pt"),
        "pn": col("gdc_ajcc_nodes_pathologic_pn"),
        "stage": col("gdc_ajcc_pathologic_tumor_stage"),
        "histology": col("gdc_histological_type"),
        "therapy_types": col("drug_therapy_types"),
        "drug_timeline": col("drug_timeline"),
        "rad_n_records": col("rad_n_records"),
        "pam50": col("cbio_SUBTYPE"),
    }).merge(rec_df, on="pid")
    d["pt_group"] = d.pt.map(t_group)
    d["pn_group"] = d.pn.map(n_group)
    d["meno_group"] = d.menopause.map(meno_group)
    # TSS is the 2nd field of the TCGA barcode when the column is empty
    d["tss"] = d["tss"].where(d["tss"] != "", d["pid"].str.split("-").str[1])

    steps = [("merged patients", len(d))]
    cur = d[d.pid.isin(set(slides.patient))]; steps.append(("has diagnostic slide", len(cur)))
    cur = cur[cur.sex != "MALE"]; steps.append(("female", len(cur)))
    cur = cur[cur.neo != "Yes"]; steps.append(("no neoadjuvant", len(cur)))
    cur = cur[cur.subtype != "unknown"]; steps.append(("subtype known (B rules)", len(cur)))
    cur = cur[cur.os_status.str.match(r"^[01]:") & (cur.os_months != "")]; steps.append(("has OS", len(cur)))
    cur = cur[cur.drugs != ""]; steps.append(("has drug record", len(cur)))
    cur = cur[cur.pfs_status.str.match(r"^[01]:")]; steps.append(("has PFS status", len(cur)))

    # one diagnostic slide per patient: the first DX file by name (DX1 when present)
    sl = slides[slides.patient.isin(set(cur.pid))].copy()
    sl["size"] = sl["size"].astype(float)
    first = sl.sort_values("filename").groupby("patient").head(1)
    pool = cur.merge(
        first[["patient", "id", "filename", "md5", "size", "state"]].rename(columns={"id": "file_id"}),
        left_on="pid", right_on="patient",
    ).drop(columns=["patient", "sex", "neo"])
    # cBioPortal PanCancer Atlas PFS = TCGA-CDR PFI (Liu et al., Cell 2018): checked 2026-11-11 against the
    # team's CDR table, 409/409 shared patients have the same event and the time within 3 days (month rounding)
    pool["event"] = pool.pfs_status.str.startswith("1:").astype(int)
    pool["pfi_days"] = (pd.to_numeric(pool.pfs_months, errors="coerce") * 30.4375).round()
    # what the patient card shows: first-year (adjuvant) treatment and treatment after recurrence
    tx = pool.apply(lambda r: summarise(r.drug_timeline, r.rad_n_records, r.event, r.pfi_days), axis=1)
    pool = pd.concat([pool, pd.DataFrame(list(tx), index=pool.index)], axis=1)
    return pool.sort_values("pid").reset_index(drop=True), steps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("team_root", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "cohort" / "pool.csv")
    a = ap.parse_args()
    pool, steps = build(a.team_root.resolve())
    for name, n in steps:
        print(f"{name:26s} {n:5d}")
    print()
    print(pool.groupby("subtype").agg(n=("pid", "size"), events=("event", "sum")).to_string())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    pool.to_csv(a.out, index=False)
    print(f"\nwrote {a.out} ({len(pool)} patients)")


if __name__ == "__main__":
    main()

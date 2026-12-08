"""환자 리포트용 고정값 (로컬): 새 슬라이드에 쓸 확률 환산식 · 저위험 기준 · 유전자 type을 JSON 하나로 고정한다.

- 확률 환산: SCAN-B 재보정 반의 Cox β · 10년 기준 생존 S0 · 평균 (c2_he_calibration.scanb_recalibration)
  + TCGA에서 잰 RNA 점수 | H&E 점수 ~ N(a + b·H&E, σ²) (c2_use_eval.relation) → conditional 확률 (Gauss-Hermite 적분).
- 저위험 기준 (리포트의 0): TCGA HR+/HER2− 교차검증 H&E 확률 < 5%인 환자의 평균 H&E 점수 · 평균 유전자 예측(z),
  유전자 예측으로 만든 점수의 TCGA 표준편차 (③ 기여를 이 단위로 나눔).
- 유전자 type · 가중치: outputs/module1/c2_gene_types.csv (gene, type, weight).
환자 개별값은 담지 않고 요약 통계만 담는다.
실행: python -m module1_recurrence.models.scripts.c2_report_params [--scores c2_validation_scores_hr_only_20261117.csv]
결과: module1_recurrence/models/c2_report_params.json
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from module1_recurrence.data.scripts.external_fetch import DATA
from module1_recurrence.models.scripts.c2_he_calibration import GH_W, GH_X, scanb_recalibration
from module1_recurrence.models.scripts.c2_use_eval import relation

PARAMS = Path(__file__).resolve().parents[1] / "c2_report_params.json"
CUTS = (0.05, 0.10)
TCGA_CV = "TCGA HR+/HER2- (CV)"


def load(path=PARAMS):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def probability(score, p):
    """H&E 점수 → 10년 원격 재발 확률 (H&E로 RNA 점수를 모르는 불확실성까지 적분)."""
    x = (p["a"] + p["b"] * np.atleast_1d(np.asarray(score, dtype=float)))[:, None] + p["sigma"] * GH_X[None, :]
    return 1 - (GH_W[None, :] / GH_W.sum() * p["s0"] ** np.exp(p["beta"] * (x - p["mean"]))).sum(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", default="c2_validation_scores_hr_only_20261117.csv", help="data/hsi 안 H&E 점수 파일")
    args = ap.parse_args()

    beta, s0, mean, _ = scanb_recalibration()
    rel, s = relation(DATA / "hsi" / args.scores)
    s.index = s.index.astype(str)
    p = {"scores_file": args.scores, "beta": beta, "s0": s0, "mean": mean,
         "a": float(rel["a"]), "b": float(rel["b"]), "sigma": float(rel["sigma"]), "he_rna_r": rel["r"], "cuts": list(CUTS)}
    tc = s[s.cohort == TCGA_CV].copy()
    tc["prob"] = probability(tc.score, p)

    gt = pd.read_csv(DATA.parent / "outputs" / "module1" / "c2_gene_types.csv", index_col="gene")
    pred = pd.read_csv(DATA / "hsi" / "c2_gene_pred.csv", index_col="id", dtype={"id": str})
    genes = [g for g in pred.columns if g != "cohort"]
    gp = pred.loc[pred.cohort == TCGA_CV, genes]
    low = tc.index[tc.prob < CUTS[0]].intersection(gp.index)
    r = pd.read_csv(DATA / "hsi" / "c2_gene_pred_r.csv", index_col="gene").cv_r
    p["low"] = {"n": len(low), "prob_mean": float(tc.loc[low, "prob"].mean()), "score_mean": float(tc.loc[low, "score"].mean()),
                "gene_mean": gp.loc[low].mean().round(6).to_dict()}
    p["gene_score_sd"] = float((gp @ gt.weight[genes]).std())
    p["gene_cv_r_median"] = float(r.median())
    p["genes"] = [{"gene": g, "type": gt.type[g], "weight": float(gt.weight[g])} for g in genes]
    PARAMS.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"low-risk {len(low)} | prob mean {100 * p['low']['prob_mean']:.1f}% | gene score sd {p['gene_score_sd']:.3f} | "
          f"genes {len(genes)} -> {PARAMS}")


if __name__ == "__main__":
    main()

"""환자별 설명 (서버): H&E에서 C2 재발 점수를 유전자 묶음별 기여로 나눠 예측한다.

C2 점수 = Σ 가중치 × 유전자 발현(z) 이므로 묶음별 합으로 나눌 수 있다:
  점수 = 증식 + 에스트로겐 + 기질 + 면역 + 기타 (묶음은 c1_overlap: METABRIC에서 표지 유전자 5개 평균과 |r| ≥ 0.5, 나머지는 기타).
묶음마다 정답 = 측정 RNA로 계산한 그 묶음의 기여 → 슬라이드 벡터(썸네일 조직 타일 평균)로 Ridge (최종 점수 모델 c2_hsi_scores와 같은 방법,
HR+/HER2−만 학습 = 기존 모델 기준). TCGA는 기관 단위 5-fold 교차검증 예측, HistologyHSI-BC는 TCGA 전체 모델.
묶음 예측의 합은 총점 예측과 거의 같다 (Ridge는 선형이라 규제 세기가 같으면 정확히 같음; 묶음마다 세기를 따로 고르므로 근사).
실행: python -m module1_recurrence.models.scripts.c2_he_explain --train data/sj/tcga_thumb --hsi data/sj/hsi \\
        --weights data/sj/tcga/c2_he/c2_signature_weights_1045.csv --modules {c1_overlap.csv}
결과: {hsi}/c2_explain_scores.csv (cohort, id, pred_{묶음}, TCGA는 measured_{묶음})
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold, cross_val_predict

from module1_recurrence.models.scripts.c2_hsi_scores import model, slide_means

MODULES = ["proliferation", "estrogen", "stroma", "immune", "other"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=Path, required=True)
    ap.add_argument("--hsi", type=Path, required=True)
    ap.add_argument("--weights", type=Path, required=True)
    ap.add_argument("--modules", type=Path, required=True, help="c1_overlap.csv (gene, module)")
    args = ap.parse_args()

    w = pd.read_csv(args.weights).set_index("covariate").weight
    mod = pd.read_csv(args.modules).set_index("gene").module.reindex(w.index).fillna("other")
    x = slide_means(args.train / "features", "TCGA-*DX1.h5")
    x.index = x.index.str[:12]
    expr = pd.read_parquet(args.train / "expr.parquet")
    pids = x.index.intersection(expr.index)
    genes = [g for g in w.index if g in expr.columns]
    e = expr.loc[pids, genes]
    z = ((e - e.mean()) / e.std()).fillna(0)
    h = slide_means(args.hsi / "features")

    tcga = pd.DataFrame(index=pids)
    hsi = pd.DataFrame(index=h.index)
    groups = pids.str[5:7].to_numpy()
    for m in [*MODULES, "total"]:
        g = genes if m == "total" else [k for k in genes if mod[k] == m]
        y = (z[g] @ w[g]).to_numpy()
        tcga[f"measured_{m}"] = y
        tcga[f"pred_{m}"] = cross_val_predict(model(), x.loc[pids].to_numpy(), y, cv=GroupKFold(5), groups=groups)
        hsi[f"pred_{m}"] = model().fit(x.loc[pids].to_numpy(), y).predict(h.to_numpy())
        print(f"{m:14s} genes {len(g):3d} | CV r with measured {np.corrcoef(tcga[f'pred_{m}'], y)[0, 1]:.3f}", flush=True)
    s = tcga[[f"pred_{m}" for m in MODULES]].sum(1)
    print("sum of module predictions vs total prediction r", round(float(np.corrcoef(s, tcga.pred_total)[0, 1]), 4))
    out = pd.concat([tcga.assign(cohort="TCGA HR+/HER2- (CV)"), hsi.assign(cohort="HistologyHSI-BC")])
    out.index.name = "id"
    out.to_csv(args.hsi / "c2_explain_scores.csv")


if __name__ == "__main__":
    main()

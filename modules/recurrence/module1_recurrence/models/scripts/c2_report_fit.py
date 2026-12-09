"""환자 리포트용 H&E 모델 저장 (서버): TCGA 전체로 학습한 두 Ridge를 파일로 남겨 새 슬라이드에 바로 쓴다.

- 점수 모델: 슬라이드 벡터(썸네일 조직 타일 H-optimus-0 특징 평균) → C2 재발 점수 (c2_hsi_scores의 전체 학습 모델과 같음).
- 유전자 모델: 같은 벡터 → C2 유전자 272개 발현 z (유전자마다 규제 세기 따로, 리포트의 유전자 설명용).
유전자 목록 · 순서는 c2_report_params.json을 따른다. --extra를 주면 점수 모델 학습에 다른 아형을 더한다 (c2_hsi_scores와 같은 방식).
기본(없음)은 리포트 고정값(c2_report_params.json, HR+만 학습한 점수)과 같은 모델이다.
실행: python -m module1_recurrence.models.scripts.c2_report_fit --train data/sj/tcga_thumb \\
        --weights data/sj/tcga/c2_he/c2_signature_weights_1045.csv --out data/sj/c2_report/models.joblib
"""
import argparse
from pathlib import Path

import joblib
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from module1_recurrence.models.scripts.c2_hsi_scores import model, slide_means
from module1_recurrence.models.scripts.c2_report_params import load
from module1_recurrence.models.scripts.p_genes import ALPHAS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=Path, required=True, help="TCGA HR+/HER2− 폴더 (features/ · expr.parquet · manifest.csv)")
    ap.add_argument("--weights", type=Path, required=True)
    ap.add_argument("--extra", type=Path, default=None, help="점수 모델 학습에만 더할 다른 아형 폴더")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    p = load()
    w = pd.read_csv(args.weights).set_index("covariate").weight
    x = slide_means(args.train / "features", "TCGA-*DX1.h5")
    x.index = x.index.str[:12]
    expr = pd.read_parquet(args.train / "expr.parquet")
    m = pd.read_csv(args.train / "manifest.csv").set_index("patient_id")

    # 점수 모델 (c2_hsi_scores와 같은 환자 · 정답)
    pids = x.index.intersection(expr.index).intersection(m.index)
    genes = [g for g in w.index if g in expr.columns]
    e = expr.loc[pids, genes]
    mu, sd = e.mean(), e.std()
    xa, ya = x.loc[pids], ((e - mu) / sd).fillna(0) @ w[genes]
    if args.extra:
        xo = slide_means(args.extra / "features", "TCGA-*DX1.h5")
        xo.index = xo.index.str[:12]
        eo = pd.read_parquet(args.extra / "expr.parquet")
        other = xo.index.intersection(eo.index).difference(pids)
        xa = pd.concat([xa, xo.loc[other]])
        ya = pd.concat([ya, ((eo.loc[other, genes] - mu) / sd).fillna(0) @ w[genes]])
    score_model = model().fit(xa.to_numpy(), ya.to_numpy())

    # 유전자 모델 (유전자별 예측과 같은 환자 · 정답)
    gl = [g["gene"] for g in p["genes"]]
    gp = x.index.intersection(expr.index)
    eg = expr.loc[gp, gl]
    z = ((eg - eg.mean()) / eg.std()).fillna(0)
    gene_model = make_pipeline(StandardScaler(), RidgeCV(alphas=ALPHAS, alpha_per_target=True)).fit(x.loc[gp].to_numpy(), z.to_numpy())

    args.out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"score_model": score_model, "gene_model": gene_model, "genes": gl, "extra": bool(args.extra),
                 "n_train": len(xa), "n_gene_train": len(gp)}, args.out)
    print(f"score model {len(xa)} slides (alpha {score_model[-1].alpha_}) | gene model {len(gp)} slides, {len(gl)} genes -> {args.out}")


if __name__ == "__main__":
    main()

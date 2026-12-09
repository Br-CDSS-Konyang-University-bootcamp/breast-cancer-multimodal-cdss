"""C2 H&E 재현도 개선 시험: 슬라이드 → C2 재발 점수(1,045명 P ∩ R 272개)를 얻는 방법들을 같은 환자 · 같은 fold로 비교한다.

정답 = TCGA 측정 RNA(log2 TPM, HR+/HER2− 환자의 평균 · 표준편차로 z-score) × C2 가중치(c2_signature_weights_1045.csv) 합.
평가 = HR+/HER2− 환자, 기관(TSS) 단위 GroupKFold(5) 교차검증 예측 (c2_hsi_scores와 같은 fold).
주 지표: 정답 점수와의 Pearson r, 현재 방법 대비 r 차이의 환자 부트스트랩 95% CI. 참고: 10년 원격 재발 C-index (사건 약 20건).
방법 (모두 CellViT 없음, ref_matched만 예외)
- thumb_mean: 썸네일 조직 타일 특징 평균 → Ridge (현재 방법, c2_hsi_scores)
- thumb_mean_plus_other: thumb_mean + 다른 아형 환자의 썸네일 조직 타일을 학습에만 추가 (CellViT 없음)
- thumb_meanstd: 평균 + 표준편차 (3,072차원) → Ridge
- all_mean: 조직 타일 전부(CellViT 단계의 타일 격자, 세포 정보는 안 씀) 평균 → Ridge
- all_mean_plus_other: all_mean + 다른 아형 환자를 학습에만 추가 (시험 fold 기관의 환자는 아형과 관계없이 학습에서 뺌)
- abmil_thumb / abmil_all_plus_other (--abmil): 타일 주의(attention) 가중 평균 회귀 (abmil.py, 환자당 무작위 MAX_BAG개 타일)
- ref_matched: RNA 조각 종양 비율에 맞춘 타일 평균 (CellViT 필요, 2026-11-11 결정으로 최종 모델에는 안 씀 → 참고)
실행: python -m module1_recurrence.models.scripts.c2_he_improve --sj data/sj [--abmil --gpu 0]
결과: {sj}/tcga/c2_he/c2_he_improve.json, c2_he_improve_scores.csv
"""
import argparse
import json
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import torch
from lifelines.utils import concordance_index
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from module1_recurrence.features.scripts.tile_sets import select
from module1_recurrence.models.scripts.abmil import SEEDS, train_predict
from module1_recurrence.models.scripts.p_genes import ALPHAS

TEN_YEARS = 3652.5
N_BOOT = 1000
MAX_BAG = 1000


def read(feat_dir, pids, purity=None, bag=False, seed=0):
    """환자별 타일 평균 · 표준편차 (bag=True면 무작위 MAX_BAG개 타일도). purity가 있으면 matched 타일 평균도."""
    rng = np.random.default_rng(seed)
    mean, sd, mat, bags = {}, {}, {}, {}
    n_no_tumor = 0
    for pid in pids:
        f = next(feat_dir.glob(f"{pid}-*DX1.h5"), None)
        if f is None:
            continue
        with h5py.File(f, "r") as h:
            x = h["features"][:].astype(np.float32)
            if purity is not None:
                keep = select(h["tumor_ratio"][:], h["n_cells"][:], "matched", purity=purity.get(pid))
                mat[pid] = x[keep].mean(0) if keep.any() else x.mean(0)  # 종양 핵 50개 이상 타일이 없으면 전체 평균
                n_no_tumor += not keep.any()
        mean[pid], sd[pid] = x.mean(0), x.std(0)
        if bag:
            bags[pid] = torch.from_numpy(x[rng.choice(len(x), min(len(x), MAX_BAG), replace=False)])
    if purity is not None:
        print(feat_dir, "patients without matched tiles (all-tile mean used):", n_no_tumor, flush=True)
    return pd.DataFrame(mean).T, pd.DataFrame(sd).T, pd.DataFrame(mat).T, bags


def ridge():
    return make_pipeline(StandardScaler(), RidgeCV(alphas=ALPHAS))


def cv(folds, hr, x, y, extra=None, fit_predict=None):
    """HR+ 환자 교차검증 예측. extra = 학습에만 더할 다른 아형 환자 (시험 fold 기관 제외)."""
    pred = pd.Series(np.nan, index=hr)
    for tr, te in folds:
        tr_ids, te_ids = list(hr[tr]), list(hr[te])
        if extra is not None:
            test_tss = {p[5:7] for p in te_ids}
            tr_ids += [p for p in extra if p[5:7] not in test_tss]
        if fit_predict is None:
            pred[te_ids] = ridge().fit(x.loc[tr_ids].to_numpy(), y[tr_ids].to_numpy()).predict(x.loc[te_ids].to_numpy())
        else:
            pred[te_ids] = fit_predict(tr_ids, te_ids)
    return pred


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sj", type=Path, required=True, help="data/sj (tcga · tcga_thumb · tcga_other · tcga_all 폴더가 있는 곳)")
    ap.add_argument("--abmil", action="store_true")
    ap.add_argument("--gpu", default="0")
    args = ap.parse_args()
    out = args.sj / "tcga" / "c2_he"
    w = pd.read_csv(out / "c2_signature_weights_1045.csv").set_index("covariate").weight
    m = pd.read_csv(args.sj / "tcga_all" / "manifest.csv").set_index("patient_id")
    expr = pd.read_parquet(args.sj / "tcga_all" / "expr.parquet")
    purity = (pd.read_csv(args.sj / "tcga" / "rna_purity.csv").set_index("patient_id").tumor_nuclei / 100).to_dict()

    hr_all = m.index[m.cohort == "HR+/HER2-"]
    thumb_mean, thumb_sd, _, thumb_bags = read(args.sj / "tcga_thumb" / "features", hr_all, bag=args.abmil)
    hr = pd.Index(sorted(thumb_mean.index.intersection(expr.index)))
    other = pd.Index(sorted(m.index[m.cohort == "other"].intersection(expr.index)))
    all_mean_hr, _, matched, all_bags_hr = read(args.sj / "tcga" / "features", hr, purity=purity, bag=args.abmil)
    all_mean_ot, _, _, all_bags_ot = read(args.sj / "tcga_other" / "features", other, bag=args.abmil)
    thumb_mean_ot, _, _, _ = read(args.sj / "tcga_other_thumb" / "features", other)
    other_thumb = pd.Index(sorted(thumb_mean_ot.index))
    other = pd.Index(sorted(all_mean_ot.index))
    hr = hr.intersection(all_mean_hr.index).intersection(matched.index)
    print("HR+", len(hr), "| other subtypes (train only)", len(other), "| with thumbnail tiles", len(other_thumb), flush=True)

    e = expr.loc[:, w.index]
    y = ((e - e.loc[hr].mean()) / e.loc[hr].std()).fillna(0) @ w
    folds = list(GroupKFold(5).split(hr, groups=hr.str[5:7]))
    all_mean = pd.concat([all_mean_hr, all_mean_ot])
    meanstd = pd.concat([thumb_mean, thumb_sd.add_suffix("_sd")], axis=1)

    s = pd.DataFrame({"truth": y[hr]})
    s["thumb_mean"] = cv(folds, hr, thumb_mean, y)
    s["thumb_mean_plus_other"] = cv(folds, hr, pd.concat([thumb_mean, thumb_mean_ot]), y, extra=other_thumb)
    s["thumb_meanstd"] = cv(folds, hr, meanstd, y)
    s["all_mean"] = cv(folds, hr, all_mean, y)
    s["all_mean_plus_other"] = cv(folds, hr, all_mean, y, extra=other)
    s["ref_matched"] = cv(folds, hr, matched, y)
    for k in s.columns[1:]:
        print(k, round(float(np.corrcoef(s[k], s.truth)[0, 1]), 3), flush=True)

    if args.abmil:
        device = f"cuda:{args.gpu}" if torch.cuda.is_available() else "cpu"
        mu, sd = y[hr].mean(), y[hr].std()

        def abmil(bags):
            def fit_predict(tr_ids, te_ids):
                ids = tr_ids + te_ids
                bl = [bags[p] for p in ids]
                yt = torch.tensor(((y[ids] - mu) / sd).to_numpy(dtype=np.float32))
                tr, te = np.arange(len(tr_ids)), np.arange(len(tr_ids), len(ids))
                return np.mean([train_predict(bl, yt, tr, te, device, seed) for seed in range(SEEDS)], axis=0) * sd + mu
            return fit_predict

        s["abmil_thumb"] = cv(folds, hr, None, y, fit_predict=abmil(thumb_bags))
        print("abmil_thumb", round(float(np.corrcoef(s.abmil_thumb, s.truth)[0, 1]), 3), flush=True)
        s["abmil_all_plus_other"] = cv(folds, hr, None, y, extra=other, fit_predict=abmil({**all_bags_hr, **all_bags_ot}))
        print("abmil_all_plus_other", round(float(np.corrcoef(s.abmil_all_plus_other, s.truth)[0, 1]), 3), flush=True)

    d = pd.read_csv(args.sj / "tcga_thumb" / "distant.csv", index_col="patient_id").reindex(hr)  # c2_hsi_scores와 같은 원격 재발
    s["T"] = d.dm_days.clip(upper=TEN_YEARS).to_numpy()
    s["E"] = ((d.dm_event == 1) & (d.dm_days <= TEN_YEARS)).astype(int).to_numpy()
    s.to_csv(out / "c2_he_improve_scores.csv")

    rng = np.random.default_rng(0)
    idx = [rng.integers(0, len(s), len(s)) for _ in range(N_BOOT)]
    r = lambda k, i: np.corrcoef(s[k].to_numpy()[i], s.truth.to_numpy()[i])[0, 1]  # noqa: E731
    ok = s["T"].notna().to_numpy()
    res = {"n_hr": len(hr), "n_other_train_only": len(other), "distant_10y": int(s.E[ok].sum()), "methods": {}}
    for k in [c for c in s.columns if c not in ("truth", "T", "E")]:
        diff = [r(k, i) - r("thumb_mean", i) for i in idx]
        res["methods"][k] = {
            "r_with_rna_score": round(r(k, np.arange(len(s))), 3),
            "r_minus_thumb_mean_95ci": [round(float(v), 3) for v in np.percentile(diff, [2.5, 97.5])],
            "sd_ratio_to_rna": round(float(s[k].std() / s.truth.std()), 3),
            "distant_c_index": round(concordance_index(s["T"][ok], -s[k][ok], s.E[ok]), 3)}
    res["methods"]["truth (RNA)"] = {"distant_c_index": round(concordance_index(s["T"][ok], -s.truth[ok], s.E[ok]), 3)}
    (out / "c2_he_improve.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

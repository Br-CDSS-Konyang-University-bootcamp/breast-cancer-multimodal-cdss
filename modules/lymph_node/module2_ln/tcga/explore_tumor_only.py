"""TCGA 탐색 분석 E1: 종양 조각만 넣으면 나아지는가 (정식 결과 AUC 0.545는 바꾸지 않음)

가설: TCGA는 수술 슬라이드라 무작위 조각 대부분이 종양이 아니고(모듈 1 판정 기준 10.5%), 우리 모델은 생검(종양 주변 위주)으로만
학습해 엉뚱한 조직에 attention을 줬다. 종양 조각만 보여 주면 생검 조건에 가까워진다.

규칙 (2026-11-27, 결과를 보기 전에 정함)
- 종양 조각: 이미 뽑은 TCGA 특징(tcga/extract_features.py) 중, 조각 중심이 모듈 1 특징 파일의 종양 타일(tumor_tile,
  모듈 1의 AI 판정) 안에 드는 조각. 특징을 다시 뽑지 않는다.
- 대상: 종양 조각이 MIN_TILES(20)장 이상이고 모듈 1 파일이 있는 환자
- 모델 · 보정 · 임계값: 정식 평가와 같음 (BCNB 사진만 모델 all_hoptimus0, 시드 3개 평균, BCNB 검증 세트 Platt · 임계값)
- 주 비교: 같은 환자에서 '전체 조각' vs '종양 조각만' AUC, 짝지은 bootstrap 2,000회로 차이의 95% 구간
- 해석: AUC가 확실히 오르면 '검체 · 조직 구성 차이'가 주된 원인, 그대로면 '염색 · 병원 차이'(E2에서 확인)가 더 크다.
  어느 쪽이든 탐색 분석으로만 보고한다.

출력: outputs/tcga/eval/explore_tumor_only.csv (환자별 두 확률), explore_tumor_only_result.csv
실행 (module2 환경): CUDA_VISIBLE_DEVICES=0 python tcga/explore_tumor_only.py     (CPU도 가능, 몇 분)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from baselines.baseline_clinical import metrics_at
from mil.abmil import GatedABMIL
from mil.calibrate import logit, sigmoid
from tcga.common import TCGA_DIR
from tcga.sanity_check import module1_tumor, in_tumor

RUN, SEEDS, MIN_TILES, N_BOOT = "all_hoptimus0", [0, 1, 2], 20, 2000


def main():
    import h5py
    import torch
    from sklearn.metrics import roc_auc_score
    device = "cuda" if torch.cuda.is_available() else "cpu"
    out = TCGA_DIR / "eval"
    out.mkdir(parents=True, exist_ok=True)
    prm = json.load(open(OUT_DIR / "calibration" / RUN / "params.json"))
    models = []
    for s in SEEDS:
        m = GatedABMIL(in_dim=1536).to(device)
        m.load_state_dict(torch.load(OUT_DIR / "mil" / RUN / f"seed{s}.pt", map_location=device))
        models.append(m.eval())

    full = pd.read_csv(out / "predictions.csv")            # 정식 평가 결과 (전체 조각)
    rows, skipped = [], {"모듈 1 파일 없음 · 형식 다름": 0, f"종양 조각 {MIN_TILES}장 미만": 0}
    with torch.no_grad():
        for k, r in enumerate(full.itertuples(), 1):
            m1, _ = module1_tumor(r.pid, float(r.mpp_x))
            if m1 is None:
                skipped["모듈 1 파일 없음 · 형식 다름"] += 1
                continue
            with h5py.File(TCGA_DIR / "features_hoptimus0" / f"{r.pid}.h5", "r") as f:
                feats, xy = f["features"][:], f["coords"][:]
            size0 = float(pd.read_csv(TCGA_DIR / "coords" / f"{r.pid}.csv")["size0"].iloc[0])
            keep = in_tumor(xy + size0 / 2, m1)
            if keep.sum() < MIN_TILES:
                skipped[f"종양 조각 {MIN_TILES}장 미만"] += 1
                continue
            x = torch.from_numpy(feats[keep]).float().to(device)
            p = float(np.mean([torch.sigmoid(mm(x)[0]).item() for mm in models]))
            rows.append({"pid": r.pid, "y": r.y, "n_tiles": len(xy), "n_tumor": int(keep.sum()),
                         "p_full": r.p_mean, "p_tumor": p})
            if k % 100 == 0:
                print(f"  {k}/{len(full)}")
    d = pd.DataFrame(rows)
    for c in ["full", "tumor"]:
        d[f"pc_{c}"] = sigmoid(prm["a"] * logit(d[f"p_{c}"].to_numpy()) + prm["b"])
    d.to_csv(out / "explore_tumor_only.csv", index=False)

    y = d["y"].to_numpy()
    rng = np.random.default_rng(0)
    diffs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            diffs.append(roc_auc_score(y[i], d["p_tumor"].to_numpy()[i]) - roc_auc_score(y[i], d["p_full"].to_numpy()[i]))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    res = []
    for c, lab in [("full", "전체 조각 (정식 평가와 같은 입력)"), ("tumor", "종양 조각만 (E1)")]:
        a = roc_auc_score(y, d[f"p_{c}"])
        mt = metrics_at(y, d[f"pc_{c}"].to_numpy(), prm["threshold"])
        res.append({"input": lab, "n": len(y), "n_pos": int(y.sum()), "auc": round(a, 3),
                    "sens": round(mt["sens"], 3), "spec": round(mt["spec"], 3), "npv": round(mt["npv"], 3),
                    "mean_p_cal": round(float(d[f"pc_{c}"].mean()), 3)})
    r = pd.DataFrame(res)
    r.to_csv(out / "explore_tumor_only_result.csv", index=False)

    print(f"\n===== 탐색 E1: 종양 조각만 (모듈 1 AI 종양 판정) — 정식 결과 아님 =====")
    print(f"대상 {len(d)}명 (N+ {int(y.sum())}) | 빠진 환자 {skipped} | 종양 조각 중앙값 {d['n_tumor'].median():.0f}장 "
          f"(전체 조각의 {(d['n_tumor'] / d['n_tiles']).median():.0%})")
    print(r.to_string(index=False))
    a_t, a_f = res[1]["auc"], res[0]["auc"]
    print(f"AUC 차이 (종양만 − 전체) {a_t - a_f:+.3f} (95% 구간 {lo:+.3f} ~ {hi:+.3f}) → "
          f"{'차이 있음' if lo > 0 or hi < 0 else '차이 있다고 말할 수 없음'}")
    print("참고: 정식 외부 검증 AUC 0.545 (993명) · BCNB 테스트 0.765 | 저장:", out)


if __name__ == "__main__":
    main()

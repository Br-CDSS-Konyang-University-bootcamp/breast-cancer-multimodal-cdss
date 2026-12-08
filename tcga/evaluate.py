"""TCGA 외부 검증 6단계: 평가 (한 번만 돌린다)

규칙 (2026-11-26, 결과를 보기 전에 정함 · 바꾸지 않는다)
- 모델: BCNB로 학습한 '사진만' 모델 all_hoptimus0 (조직 전체 · 임상 정보 없음 · 시드 0 · 1 · 2 평균).
  TCGA에는 종양 크기(cm)가 없어 사진+임상 모델은 쓰지 않는다. TCGA로 다시 학습하거나 설정을 고르지 않는다.
- 입력: tcga/extract_features.py 특징 (목표 배율 0.38 µm/px, 256 → 224, 슬라이드당 최대 4,096조각) 전부.
- 확률 · 판정: BCNB 검증 세트에서 정한 Platt 보정과 임계값(outputs/calibration/all_hoptimus0/params.json)을 그대로.
- 주 지표: AUC (95% bootstrap 구간 2,000회). 판정 지표: 고정 임계값에서 민감도 · 특이도 · NPV · PPV.
  보정: 평균 예측 확률 vs 실제 N+ 비율, ECE, Brier. TCGA의 N+ 비율(약 51%)은 BCNB(38%)와 달라
  확률이 실제보다 낮게 나올 수 있다 → 판정 지표와 보정은 '참고', AUC를 주 결과로 본다.
- 보조 (미리 정한 3개만)
  1. 스캐너 배율별: 40배 vs 20배 슬라이드
  2. 미세 전이(N1mi) 환자를 빼고 다시 (생검으로 잡기 가장 어려운 경계 환자)
  3. BCNB 테스트 세트 결과(같은 모델 0.765)와 나란히 표시
해석 한계: TCGA는 생검이 아닌 수술 슬라이드이고, 수술 전 영상에서 림프절 음성인 환자만 고른 것이 아니다.
결과는 '조건이 다른 외부 데이터에서의 참고 성능'으로 보고한다.

출력: outputs/tcga/eval/predictions.csv (환자별 시드 확률 · 평균 · 보정 확률 · 판정 · 라벨), result.csv
실행 (서버, module2 환경, GPU 또는 CPU):  CUDA_VISIBLE_DEVICES=0 python tcga/evaluate.py
      다른 encoder (2026-11-27, 같은 규칙):     CUDA_VISIBLE_DEVICES=0 python tcga/evaluate.py --encoder genbio
      → 모델 all_{encoder} · 특징 features_{encoder} · 보정 calibration/all_{encoder}, 결과 eval/ (hoptimus0) 또는 eval_{encoder}/
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from baselines.baseline_clinical import auc_ci, metrics_at
from mil.calibrate import ece, brier, logit, sigmoid
from mil.abmil import GatedABMIL
from tcga.common import TCGA_DIR

SEEDS, N_BOOT = [0, 1, 2], 2000
RUN, FEAT = "all_hoptimus0", "features_hoptimus0"     # main()에서 --encoder로 바꿈
BCNB_TEST_AUC = 0.765


def predict_all(pids, device):
    import h5py
    import torch
    fdir = TCGA_DIR / FEAT
    models = []
    for s in SEEDS:
        sd = torch.load(OUT_DIR / "mil" / RUN / f"seed{s}.pt", map_location=device)
        m = GatedABMIL(in_dim=sd["fc.0.weight"].shape[1]).to(device)
        m.load_state_dict(torch.load(OUT_DIR / "mil" / RUN / f"seed{s}.pt", map_location=device))
        models.append(m.eval())
    rows = []
    with torch.no_grad():
        for k, pid in enumerate(pids, 1):
            with h5py.File(fdir / f"{pid}.h5", "r") as f:
                x = torch.from_numpy(f["features"][:]).float().to(device)
            ps = [torch.sigmoid(m(x)[0]).item() for m in models]
            rows.append({"pid": pid, **{f"p_seed{s}": p for s, p in zip(SEEDS, ps)}, "p_mean": float(np.mean(ps))})
            if k % 100 == 0:
                print(f"  {k}/{len(pids)}")
    return pd.DataFrame(rows)


def block(name, y, p_raw, p_cal, thr):
    a, lo, hi = auc_ci(y, p_raw, n_boot=N_BOOT)
    m = metrics_at(y, p_cal, thr)
    pred = p_cal >= thr
    ppv = float((y[pred] == 1).mean()) if pred.any() else np.nan
    return {"set": name, "n": len(y), "n_pos": int(y.sum()), "pos_rate": round(float(y.mean()), 3),
            "auc": round(a, 3), "auc_lo": round(lo, 3), "auc_hi": round(hi, 3),
            "sens": round(m["sens"], 3), "spec": round(m["spec"], 3), "npv": round(m["npv"], 3), "ppv": round(ppv, 3),
            "flagged_frac": round(float(pred.mean()), 3), "mean_p_cal": round(float(p_cal.mean()), 3),
            "ece": round(ece(y, p_cal), 3), "brier": round(brier(y, p_cal), 3)}


def main():
    import argparse
    import torch
    global RUN, FEAT
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", default="hoptimus0")
    args = ap.parse_args()
    RUN, FEAT = f"all_{args.encoder}", f"features_{args.encoder}"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    out = TCGA_DIR / ("eval" if args.encoder == "hoptimus0" else f"eval_{args.encoder}")
    out.mkdir(parents=True, exist_ok=True)
    prm = json.load(open(OUT_DIR / "calibration" / RUN / "params.json"))

    coh = pd.read_csv(TCGA_DIR / "cohort.csv")
    info = pd.read_csv(TCGA_DIR / "slide_info.csv")[["pid", "objective", "mpp_x"]]
    have = {p.stem for p in (TCGA_DIR / FEAT).glob("*.h5")}
    d = coh.merge(info, on="pid")
    d = d[d["pid"].isin(have)].reset_index(drop=True)
    print(f"장치: {device} | 모델 {RUN} (사진만, BCNB 학습) | 특징 있는 환자 {len(d)}명 (N+ {int(d['y'].sum())}) | 임계값 {prm['threshold']:.3f}")

    pred = predict_all(d["pid"].tolist(), device)
    d = d.merge(pred, on="pid")
    d["p_cal"] = sigmoid(prm["a"] * logit(d["p_mean"].to_numpy()) + prm["b"])
    d["flag"] = (d["p_cal"] >= prm["threshold"]).astype(int)
    d.to_csv(out / "predictions.csv", index=False)

    thr = prm["threshold"]
    y, pr, pc = d["y"].to_numpy(), d["p_mean"].to_numpy(), d["p_cal"].to_numpy()
    res = [block("TCGA 전체", y, pr, pc, thr)]
    for obj in ["40", "20"]:
        g = (d["objective"].astype(str).str.replace(".0", "", regex=False) == obj).to_numpy()
        if g.sum() > 20 and y[g].min() != y[g].max():
            res.append(block(f"{obj}배 슬라이드", y[g], pr[g], pc[g], thr))
    g = ~d["pn_raw"].astype(str).str.upper().str.replace(" ", "").str.startswith("N1MI").to_numpy()
    res.append(block("미세 전이(N1mi) 제외", y[g], pr[g], pc[g], thr))
    r = pd.DataFrame(res)
    r.to_csv(out / "result.csv", index=False)

    pd.set_option("display.width", 220)
    print("\n===== TCGA 외부 검증 (BCNB 사진만 모델, 설정 그대로) =====")
    print(r[["set", "n", "n_pos", "auc", "auc_lo", "auc_hi", "sens", "spec", "npv", "ppv", "flagged_frac", "mean_p_cal", "ece"]].to_string(index=False))
    print(f"\n참고: H-optimus-0 사진만 모델의 BCNB 테스트 AUC {BCNB_TEST_AUC} (다른 encoder는 자기 BCNB 테스트와 비교) | TCGA N+ 비율 {y.mean():.0%} (BCNB 38%) → 보정 확률은 참고로만")
    print("한계: 수술 슬라이드 · 영상 cN0 선택 없음 → '조건이 다른 외부 데이터의 참고 성능' | 저장:", out)


if __name__ == "__main__":
    main()

"""TCGA 외부 검증 3단계: TCGA를 '자'로 써서 BCNB 배율 다시 재기 (라벨을 보지 않는 시험)

배경: BCNB 슬라이드에는 배율 정보가 없어, 핵 분할 시험(checks/check_nuclei.py)으로 '×2.5로 키우면 핵 크기가 맞다' →
약 0.6 µm/px로 추정했다. TCGA는 배율을 정확히 안다.

방법 (2026-11-26, 결과를 보기 전에 정함)
1. TCGA: 40배(mpp 0.23–0.26) 슬라이드 N_SLIDES장을 무작위로 골라(라벨은 보지 않음) 조직 조각 PER_SLIDE장씩을
   원래 배율 그대로(≈ 0.25 µm/px = 핵 분할 모델의 학습 배율) HoVer-Net에 넣고, 염증세포(대부분 림프구) 핵 지름을 잰다.
   조각마다 중앙값 → 전체 중앙값 = D (모델 px).
2. BCNB: checks/check_nuclei.py 결과(outputs/check_nuclei/nuclei.csv, 같은 통계)에서 배율 s별 염증세포 핵 지름 d(s).
   d(s*) = D가 되는 s*를 직선 보간(범위 밖이면 가장 가까운 두 점으로 외삽)으로 찾는다.
3. BCNB 실제 배율 ≈ 0.25 × s* µm/px. 4단계 조각 자르기의 목표 배율(target_mpp)로 쓴다 (소수 둘째 자리).
   BCNB 쪽 배율 점이 s* 양쪽에 있도록, 필요하면 check_nuclei를 --scales 2 2.5 3 3.5로 다시 돌린다.
참고로 종양세포 · 결합조직 핵 지름으로 같은 계산을 한 값도 함께 보여 준다 (주 결과는 염증세포).

출력: outputs/tcga/check_scale/tcga_nuclei.csv, result.json, 조각 그림 몇 장 (overlay_*.png)
실행 (서버, module2_cell 환경 + openslide, GPU 1번):
  CUDA_VISIBLE_DEVICES=1 python tcga/check_scale.py
  python tcga/check_scale.py --reuse     # TCGA 쪽은 저장된 tcga_nuclei.csv를 다시 쓰고 BCNB 쪽 계산만 다시 (GPU 불필요)
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from tcga.common import TCGA_DIR, SlideReader, load_cohort, tissue_grid
from wsi_pipeline.nuclei import TYPES, MODEL_MPP, load_model, segment, overlay, nucleus_table

N_SLIDES, PER_SLIDE, N_FIG = 10, 30, 6
REF = {"Inflammatory": "염증세포 (주 결과)", "Neoplastic": "종양세포 (참고)", "Connective": "결합조직 (참고)"}


def diam_px(rows, t):
    a = [r["area_um2"] / MODEL_MPP ** 2 for r in rows if r["type"] == t]     # 모델 px² 로 되돌림
    return float(np.median([2 * math.sqrt(x / math.pi) for x in a])) if a else np.nan


def solve_scale(bcnb, col, D):
    """BCNB 배율별 지름 d(s)에서 d(s*) = D인 s* (직선 보간/외삽)"""
    pts = bcnb.groupby("scale")[col].median().dropna().sort_index()
    if len(pts) < 2 or np.isnan(D):
        return np.nan, pts.to_dict()
    s, d = pts.index.to_numpy(float), pts.to_numpy(float)
    i = int(np.clip(np.searchsorted(d, D), 1, len(s) - 1))     # d가 s와 함께 커진다고 가정
    s0, s1, d0, d1 = s[i - 1], s[i], d[i - 1], d[i]
    return float(s0 + (D - d0) * (s1 - s0) / (d1 - d0)), pts.round(1).to_dict()


def main():
    import torch
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-slides", type=int, default=N_SLIDES)
    ap.add_argument("--per-slide", type=int, default=PER_SLIDE)
    ap.add_argument("--reuse", action="store_true", help="저장된 TCGA 핵 지름을 다시 씀")
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rng = np.random.default_rng(0)
    out = TCGA_DIR / "check_scale"
    out.mkdir(parents=True, exist_ok=True)

    if args.reuse:
        t = pd.read_csv(out / "tcga_nuclei.csv")
        print(f"저장된 TCGA 핵 지름 사용: 조각 {len(t)}장")
    else:
        t = measure_tcga(args, device, rng, out)
    report(t, out)


def measure_tcga(args, device, rng, out):
    d = load_cohort()
    d = d[(d["mpp_x"] >= 0.23) & (d["mpp_x"] <= 0.26)]
    pick = d.iloc[sorted(rng.choice(len(d), args.n_slides, replace=False))]
    print(f"장치: {device} | 40배 슬라이드 {len(d)}장 중 {len(pick)}장 · 조각 {args.per_slide}장씩 (라벨은 쓰지 않음)")
    model = load_model(device)

    rows, nfig = [], 0
    for r in pick.itertuples():
        rd = SlideReader(r.slide)
        xy, size0, _ = tissue_grid(rd, r.mpp_x, r.mpp_x)          # 원래 배율 그대로 256px 격자
        if not xy:
            print(f"  {r.pid}: 조직 조각 없음, 건너뜀")
            continue
        for k in rng.choice(len(xy), min(args.per_slide, len(xy)), replace=False):
            x, y = xy[k]
            tile, inst, tp = segment(model, rd, x, y, 1.0, device)
            nuc, info = nucleus_table(inst, tp)
            rows.append({"pid": r.pid, "mpp": r.mpp_x, "x": x, "y": y, "n_nuclei": len(nuc),
                         **{f"diam_{t}": diam_px(nuc, i) for i, t in TYPES.items()}})
            if nfig < N_FIG and len(nuc) > 20:
                overlay(tile, info).resize((512, 512)).save(out / f"overlay_{r.pid}_{x}_{y}.png")
                nfig += 1
        rd.close()
        print(f"  {r.pid} (mpp {r.mpp_x:.3f}) 끝")
    t = pd.DataFrame(rows)
    t.to_csv(out / "tcga_nuclei.csv", index=False)
    return t


def report(t, out):
    bcnb = pd.read_csv(OUT_DIR / "check_nuclei" / "nuclei.csv")
    res = {}
    print("\n===== TCGA(배율 정확) 핵 지름으로 BCNB 배율 재기 =====")
    for name, lab in REF.items():
        col = f"diam_{name}"
        D = float(t[col].median())
        s_star, pts = solve_scale(bcnb, col, D)
        mpp = round(MODEL_MPP * s_star, 2) if not np.isnan(s_star) else None
        res[name] = {"tcga_diam_px": round(D, 1), "tcga_diam_um": round(D * MODEL_MPP, 2), "bcnb_by_scale": pts,
                     "s_star": None if np.isnan(s_star) else round(s_star, 2), "bcnb_mpp": mpp}
        print(f"{lab:16s} TCGA 지름 {D:.1f}px ({D * MODEL_MPP:.1f} µm) | BCNB 배율별 {pts} → s* = {s_star:.2f} → BCNB ≈ {mpp} µm/px")
    main_mpp = res["Inflammatory"]["bcnb_mpp"]
    res["target_mpp"] = main_mpp
    json.dump(res, open(out / "result.json", "w"), ensure_ascii=False, indent=2)
    s_vals = sorted(res["Inflammatory"]["bcnb_by_scale"])
    s_star = res["Inflammatory"]["s_star"]
    if s_star is not None and not (s_vals[0] <= s_star <= s_vals[-1]):
        print(f"주의: s* = {s_star}가 BCNB 시험 배율 {s_vals} 밖입니다 (외삽). check_nuclei.py를 s*를 감싸는 배율로 다시 돌린 뒤 이 코드를 다시 실행하세요.")
    print(f"\n→ 4단계 목표 배율(target_mpp) = {main_mpp} µm/px (염증세포 기준) | 그림: {out}")


if __name__ == "__main__":
    main()

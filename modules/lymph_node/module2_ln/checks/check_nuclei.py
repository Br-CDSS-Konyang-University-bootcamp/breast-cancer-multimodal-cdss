"""핵 분할 배율 시험 (2단계 '의심 부위 세포 분석'을 시작하기 전 관문, 2026-11-19)

질문: HoVer-Net(PanNuke, 0.25 μm/px = 40배로 학습)을 BCNB 조각에 몇 배로 키워 넣어야 핵을 제대로 찾나?
BCNB 슬라이드에는 배율 정보가 없어서, 원본(×1) · ×1.5 · ×2로 돌려 비교한다.

시험 대상: **학습 세트** 슬라이드만 (테스트 세트는 보지 않는다)
- 슬라이드마다 의사 종양 표시 안 조각 PER_IN장 + 표시에서 FAR 픽셀 이상 떨어진 조각 PER_OUT장

판단 기준 (결과를 보기 전에 정함)
1. 림프구로 보이는 염증세포 핵의 지름 중앙값이 모델 해상도에서 20–36픽셀 (0.25 μm/px 기준 약 5–9 μm,
   림프구 핵은 약 6–8 μm). 이 범위에 드는 배율이 BCNB의 실제 배율에 가깝다.
2. 종양 표시 안 조각의 종양세포(Neoplastic) 비율이 멀리 떨어진 조각보다 높다.
3. 그림(핵 윤곽)을 눈으로 봤을 때 핵 하나를 둘로 쪼개거나 여러 개를 하나로 묶지 않는다.
→ 셋을 만족하는 배율이 없으면 2단계는 '향후 과제'로 기록하고 멈춘다.

출력: outputs/check_nuclei/
- nuclei.csv           : 조각 · 배율별 핵 수, 종류별 비율, 종류별 지름 중앙값(모델 픽셀)
- overlay_{pid}_{x}_{y}.png : 배율별 핵 윤곽 그림을 옆으로 이어 붙임 (종양세포 빨강, 염증세포 초록, 결합조직 파랑,
                         괴사 노랑, 정상 상피 주황). BCNB 원본이 들어가므로 GitHub에 올리지 않는다.

설치 (서버, 기존 module2 환경은 그대로 두고 복제본에)
  conda create -n module2_cell --clone module2
  conda activate module2_cell
  pip install tiatoolbox==2.1.3

실행: CUDA_VISIBLE_DEVICES=1 python checks/check_nuclei.py            (GPU, 몇 분)
      CUDA_VISIBLE_DEVICES=1 python checks/check_nuclei.py --n-slides 3 --scales 1 2
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, WSI_DIR, COORDS_DIR
from baselines.baseline_clinical import load_split
from wsi_pipeline.select_annotated import load_polygons
from wsi_pipeline.nuclei import PATCH, TYPES, segment, overlay

Image.MAX_IMAGE_PIXELS = None
PER_IN, PER_OUT, FAR = 4, 2, 1024


def min_edge_distance(pts, poly):
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    ap = pts[:, None, :] - a[None]
    t = np.clip((ap * ab[None]).sum(-1) / ((ab ** 2).sum(-1)[None] + 1e-12), 0, 1)
    return np.linalg.norm(pts[:, None, :] - (a[None] + t[..., None] * ab[None]), axis=-1).min(axis=1)


def pick_patches(pid, rng):
    """종양 표시 안 PER_IN장 + 멀리 떨어진 PER_OUT장의 (x, y, 'in'/'far')"""
    xy = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
    inside = pd.read_csv(OUT_DIR / "annotated_v2" / f"{pid}.csv")["in_tumor"].to_numpy().astype(bool)
    centers = xy.astype(float) + PATCH / 2
    dist = np.full(len(xy), np.inf)
    for poly in load_polygons(pid):
        dist = np.minimum(dist, min_edge_distance(centers, np.asarray(poly, float)))
    pos, neg = np.where(inside)[0], np.where(~inside & (dist >= FAR))[0]
    out = [(*xy[i], "in") for i in rng.choice(pos, min(PER_IN, len(pos)), replace=False)]
    out += [(*xy[i], "far") for i in rng.choice(neg, min(PER_OUT, len(neg)), replace=False)] if len(neg) else []
    return out


def describe(inst, tp, info):
    """핵 수 · 종류별 비율 · 종류별 등가 지름 중앙값 (모델 픽셀)"""
    ids, areas = np.unique(inst[inst > 0], return_counts=True)
    area = dict(zip(ids.tolist(), areas.tolist()))
    rows = [(int(v["type"]), area.get(int(k), 0)) for k, v in info.items()]
    row = {"n_nuclei": len(rows)}
    for t, name in TYPES.items():
        a = [ar for ty, ar in rows if ty == t]
        row[f"frac_{name}"] = round(len(a) / max(len(rows), 1), 3)
        row[f"diam_{name}"] = round(float(np.median([2 * math.sqrt(x / math.pi) for x in a])), 1) if a else np.nan
    return row


def main():
    import torch
    from tiatoolbox.models.architecture import get_pretrained_model
    from tiatoolbox.models.architecture.hovernet import HoVerNet
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-slides", type=int, default=5)
    ap.add_argument("--scales", type=float, nargs="+", default=[1.0, 1.5, 2.0])
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rng = np.random.default_rng(args.seed)
    out = OUT_DIR / "check_nuclei"
    out.mkdir(parents=True, exist_ok=True)

    model, _ = get_pretrained_model("hovernet_fast-pannuke")
    model = model.to(device).eval()
    ann = pd.read_csv(OUT_DIR / "annotated_v2" / "summary.csv", dtype={"pid": str}).set_index("pid")
    train = [p for p, s in load_split().items() if s == "train" and p in ann.index
             and ann.loc[p, "status"] == "ok" and ann.loc[p, "n_tumor"] >= PER_IN]
    pids = sorted(rng.choice(train, args.n_slides, replace=False).tolist(), key=int)
    print(f"장치: {device} | 시험 슬라이드(학습 세트): {pids} | 배율: {args.scales}")

    rows = []
    for pid in pids:
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
        for x, y, where in pick_patches(pid, rng):
            panels = []
            for s in args.scales:
                tile, inst, tp = segment(model, img, int(x), int(y), s, device)
                info = HoVerNet.get_instance_info(inst, tp, verbose=False)
                rows.append({"pid": pid, "x": int(x), "y": int(y), "where": where, "scale": s, **describe(inst, tp, info)})
                panels.append(overlay(tile, info).resize((512, 512)))
            sheet = Image.new("RGB", (512 * len(panels), 512), "white")
            for j, p in enumerate(panels):
                sheet.paste(p, (512 * j, 0))
            sheet.save(out / f"overlay_{pid}_{int(x)}_{int(y)}_{where}.png")
        print(f"  {pid} 끝")
        del img

    df = pd.DataFrame(rows)
    df.to_csv(out / "nuclei.csv", index=False)
    pd.set_option("display.width", 200)
    print("\n===== 배율별 요약 (판단 기준: 염증세포 핵 지름 20–36픽셀, 종양 안 > 멀리의 종양세포 비율) =====")
    for s, g in df.groupby("scale"):
        inside, far = g[g["where"] == "in"], g[g["where"] == "far"]
        print(f"×{s}: 핵 수 중앙값 {g['n_nuclei'].median():.0f} | 염증세포 핵 지름 중앙값 {g['diam_Inflammatory'].median():.1f}px "
              f"| 종양세포 핵 지름 {g['diam_Neoplastic'].median():.1f}px | 종양세포 비율 종양 안 {inside['frac_Neoplastic'].mean():.2f} "
              f"vs 멀리 {far['frac_Neoplastic'].mean():.2f}")
    print("그림을 꼭 함께 볼 것 (빨강 종양세포 · 초록 염증세포 · 파랑 결합조직 · 노랑 괴사 · 주황 정상 상피) · 저장 위치:", out)


if __name__ == "__main__":
    main()

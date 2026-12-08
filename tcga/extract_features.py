"""TCGA 외부 검증 5단계: 조각 특징 추출 (BCNB와 같은 encoder · 같은 입력 방식)

- 조각: tcga/make_tiles.py 좌표 (목표 배율 약 0.38 µm/px에서 256 × 256, 슬라이드당 최대 4,096장)
- 입력: 256 × 256을 224로 줄여 H-optimus-0 (encoder 고정, 색 보정 없음) — wsi_pipeline/extract_features.py와 같음
- 슬라이드 읽기는 CPU 작업자들이 나눠서, 특징 계산은 GPU가 한다. 중간에 멈춰도 다시 실행하면 끝난 슬라이드는 건너뛴다.

출력: outputs/tcga/features_hoptimus0/{pid}.h5 (features: 조각 수 × 1,536 float16, coords: level 0 x, y)
      outputs/tcga/features_hoptimus0/summary.csv
모듈 1의 TCGA 특징(512px · 0.25 µm/px)과는 설정이 달라 폴더를 나눈다.

실행 (서버, module2 환경 + openslide, GPU — 비어 있는 쪽)
  CUDA_VISIBLE_DEVICES=0 python tcga/extract_features.py --limit 3     # 먼저 3장 시험 (시간 확인)
  CUDA_VISIBLE_DEVICES=0 python tcga/extract_features.py               # 전체 (tmux 안에서)
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from tcga.common import TCGA_DIR, PATCH, SlideReader, load_cohort
from wsi_pipeline.encoders import DIMS, load_encoder, embed_uint8

SIZE = 224
COORDS = TCGA_DIR / "coords"


def read_patches(slide, coords_csv):
    c = pd.read_csv(coords_csv)
    xy, size0 = c[["x", "y"]].to_numpy(dtype=np.int64), float(c["size0"].iloc[0])
    rd = SlideReader(slide)
    patches = np.empty((len(xy), SIZE, SIZE, 3), dtype=np.uint8)
    for i, (x, y) in enumerate(xy):
        patches[i] = np.asarray(rd.read_patch(x, y, size0, PATCH).resize((SIZE, SIZE), Image.BILINEAR))
    rd.close()
    return patches, xy


class SlideSet:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        pid, slide = self.rows[i]
        t0 = time.time()
        try:
            p, xy = read_patches(slide, COORDS / f"{pid}.csv")
            return pid, p, xy, time.time() - t0, ""
        except BaseException as e:
            return pid, None, None, time.time() - t0, f"{type(e).__name__}: {e}"[:200]


def keep_as_is(item):
    return item


def save_h5(path, feats, coords, encoder, target_mpp):
    import h5py
    tmp = path.with_suffix(".tmp")
    with h5py.File(tmp, "w") as f:
        f.create_dataset("features", data=feats.astype(np.float16))
        f.create_dataset("coords", data=coords)
        f.attrs.update({"encoder": encoder, "patch": PATCH, "input": SIZE, "target_mpp": target_mpp, "color_norm": "none"})
    tmp.replace(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", default="hoptimus0", choices=sorted(DIMS))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=6, help="슬라이드를 동시에 읽는 CPU 작업자 수")
    ap.add_argument("--batch", type=int, default=128)
    args = ap.parse_args()

    import torch
    from torch.utils.data import DataLoader
    device = "cuda" if torch.cuda.is_available() else "cpu"
    out = TCGA_DIR / f"features_{args.encoder}"
    out.mkdir(parents=True, exist_ok=True)
    summary = out / "summary.csv"

    tiles = pd.read_csv(TCGA_DIR / "tiles_summary.csv").drop_duplicates("pid", keep="last")
    tiles = tiles[tiles["n_tissue"].notna()]
    target = float(tiles["target_mpp"].iloc[0])
    d = load_cohort()
    d = d[d["pid"].isin(tiles["pid"])]
    todo = [(r.pid, r.slide) for r in d.itertuples() if not (out / f"{r.pid}.h5").exists()]
    if args.limit:
        todo = todo[:args.limit]
    print(f"장치: {device} | encoder {args.encoder} | 목표 배율 {target} µm/px | 조각 좌표 있는 슬라이드 {len(d)}장 중 남은 {len(todo)}장")
    if not todo:
        return

    model, mean, std = load_encoder(args.encoder, device)
    loader = DataLoader(SlideSet(todo), batch_size=None, num_workers=args.workers, collate_fn=keep_as_is,
                        prefetch_factor=2 if args.workers else None)
    t_start = time.time()
    for k, (pid, patches, xy, read_sec, err) in enumerate(loader, 1):
        row = {"pid": pid, "n_patches": 0, "read_sec": round(read_sec, 1), "embed_sec": 0.0, "error": err}
        if not err:
            t0 = time.time()
            feats = np.concatenate([embed_uint8(model, patches[i:i + args.batch], mean, std, device)
                                    for i in range(0, len(patches), args.batch)])
            if not np.isfinite(feats).all():
                row["error"] = "NaN 또는 inf 특징"
            else:
                save_h5(out / f"{pid}.h5", feats, xy, args.encoder, target)
            row.update(n_patches=len(patches), embed_sec=round(time.time() - t0, 1))
        pd.DataFrame([row]).to_csv(summary, mode="a", header=not summary.exists(), index=False)
        m = (time.time() - t_start) / 60
        print(f"{k}/{len(todo)} {pid}: 조각 {row['n_patches']}장 | 읽기 {row['read_sec']}초 · 계산 {row['embed_sec']}초"
              f"{' | 오류: ' + row['error'] if row['error'] else ''} | 경과 {m:.1f}분, 남은 예상 {m / k * (len(todo) - k):.0f}분")

    print(f"\n완료 파일 {len(list(out.glob('*.h5')))}개 | 저장 위치: {out}")


if __name__ == "__main__":
    main()

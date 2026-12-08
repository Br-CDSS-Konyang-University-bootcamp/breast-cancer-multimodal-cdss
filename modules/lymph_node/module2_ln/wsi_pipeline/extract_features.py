"""⑤·⑥ 1,058장 전체의 패치 특징 추출 → 슬라이드별 .h5

- encoder: H-optimus-0 (encoder 고정), 배율 x1 = 원본 256 × 256을 224로 줄여 넣음 (2026-11-11 check_encoder 결과로 확정)
- 색 보정(Macenko)은 하지 않음 (BCNB는 병원 한 곳 · 스캐너 한 대, 2026-11-11 결정)
- 패치 위치: outputs/coords_v2/{환자번호}.csv (make_coords.py 결과)
- 슬라이드 읽기(큰 JPG 디코딩)는 CPU 여러 개가 동시에, 특징 계산은 GPU가 한다

출력
- outputs/features_{encoder}/{환자번호}.h5 : features (패치 수 × 1,536, float16), coords (패치 수 × 2, 원본 해상도 x, y)
- outputs/features_{encoder}/summary.csv   : 슬라이드별 패치 수 · 걸린 시간

중간에 멈춰도 다시 실행하면 끝난 슬라이드는 건너뛴다.

실행 예 (서버, GPU 1번)
  CUDA_VISIBLE_DEVICES=1 python wsi_pipeline/extract_features.py --limit 5   # 먼저 5장 시험
  CUDA_VISIBLE_DEVICES=1 python wsi_pipeline/extract_features.py             # 전체
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import WSI_DIR, COORDS_DIR, OUT_DIR
from wsi_pipeline.encoders import DIMS, load_encoder, embed_uint8

Image.MAX_IMAGE_PIXELS = None
PATCH = 256
SIZE = 224


def read_patches(pid):
    """슬라이드를 한 번만 열어 좌표대로 패치를 자르고 224로 줄인다 → (패치 uint8 배열, 좌표 배열)"""
    coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy(dtype=np.int32)
    img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
    patches = np.empty((len(coords), SIZE, SIZE, 3), dtype=np.uint8)
    for i, (x, y) in enumerate(coords):
        patches[i] = np.asarray(img.crop((x, y, x + PATCH, y + PATCH)).resize((SIZE, SIZE), Image.BILINEAR))
    return patches, coords


def keep_as_is(item):
    return item


class SlideSet:
    """DataLoader용: 슬라이드 하나 = 항목 하나 (읽기를 CPU 작업자들이 나눠서 미리 해 둠)"""
    def __init__(self, pids):
        self.pids = pids

    def __len__(self):
        return len(self.pids)

    def __getitem__(self, i):
        pid = self.pids[i]
        t0 = time.time()
        try:
            patches, coords = read_patches(pid)
            return pid, patches, coords, time.time() - t0, ""
        except Exception as e:
            return pid, None, None, time.time() - t0, str(e)


def save_h5(path, feats, coords, encoder):
    import h5py
    tmp = path.with_suffix(".tmp")
    with h5py.File(tmp, "w") as f:
        f.create_dataset("features", data=feats.astype(np.float16))
        f.create_dataset("coords", data=coords)
        f.attrs.update({"encoder": encoder, "patch": PATCH, "input": SIZE, "scale": "x1", "color_norm": "none"})
    tmp.replace(path)   # 다 쓴 다음에 이름을 바꿔서, 중간에 멈춰도 반쯤 쓴 파일이 남지 않게 함


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", default="hoptimus0", choices=sorted(DIMS))
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 이 장수만 (시험용)")
    ap.add_argument("--ids", nargs="+", help="이 환자번호만")
    ap.add_argument("--workers", type=int, default=8, help="슬라이드를 동시에 읽는 CPU 작업자 수")
    ap.add_argument("--batch", type=int, default=128)
    args = ap.parse_args()

    import torch
    from torch.utils.data import DataLoader
    device = "cuda" if torch.cuda.is_available() else "cpu"
    out = OUT_DIR / f"features_{args.encoder}"
    out.mkdir(parents=True, exist_ok=True)
    summary = out / "summary.csv"

    pids = sorted((p.stem for p in COORDS_DIR.glob("*.csv")), key=int)
    if args.ids:
        pids = [p for p in pids if p in set(args.ids)]
    if args.limit:
        pids = pids[:args.limit]
    todo = [p for p in pids if not (out / f"{p}.h5").exists()]
    print(f"장치: {device} | encoder: {args.encoder} | 대상 {len(pids)}장 중 남은 {len(todo)}장")
    if not todo:
        return

    model, mean, std = load_encoder(args.encoder, device)
    loader = DataLoader(SlideSet(todo), batch_size=None, num_workers=args.workers,
                        collate_fn=keep_as_is, prefetch_factor=2 if args.workers else None)
    t_start = time.time()
    for k, (pid, patches, coords, read_sec, err) in enumerate(loader, 1):
        row = {"pid": pid, "n_patches": 0, "read_sec": round(read_sec, 1), "embed_sec": 0.0, "error": err}
        if not err:
            t0 = time.time()
            feats = np.concatenate([embed_uint8(model, patches[i:i + args.batch], mean, std, device)
                                    for i in range(0, len(patches), args.batch)]) if len(patches) else \
                np.zeros((0, DIMS[args.encoder]), dtype=np.float32)
            if not np.isfinite(feats).all():
                row["error"] = "NaN 또는 inf 특징"
            else:
                save_h5(out / f"{pid}.h5", feats, coords, args.encoder)
            row.update(n_patches=len(patches), embed_sec=round(time.time() - t0, 1))
        pd.DataFrame([row]).to_csv(summary, mode="a", header=not summary.exists(), index=False)
        done_min = (time.time() - t_start) / 60
        print(f"{k}/{len(todo)} {pid}: 패치 {row['n_patches']}장 | 읽기 {row['read_sec']}초 · 계산 {row['embed_sec']}초"
              f"{' | 오류: ' + row['error'] if row['error'] else ''} | 경과 {done_min:.1f}분, "
              f"남은 예상 {done_min / k * (len(todo) - k):.0f}분")

    s = pd.read_csv(summary, dtype={"pid": str})
    print("\n===== 요약 =====")
    print("완료 파일:", len(list(out.glob("*.h5"))), "| 오류:", s["error"].notna().sum(), s[s["error"].notna()]["pid"].tolist()[:20])
    print("저장 위치:", out)


if __name__ == "__main__":
    main()

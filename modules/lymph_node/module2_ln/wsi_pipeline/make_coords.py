"""②·③ 1,058장 전체의 패치 좌표 만들기 (이전 이름: batch_coords.py)

출력
- outputs/coords_v2/{환자번호}.csv : 패치 왼쪽 위 좌표 (x, y), 조직 비율 >= USE
- outputs/summary_v2.csv           : 슬라이드별 요약 (조직 비율, 잉크 비율, 기준별 패치 수 · 원저자 패치 포함률)

중간에 멈춰도 다시 실행하면 끝난 슬라이드는 건너뛴다.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import WSI_DIR, AUTHOR_PATCH_DIR, COORDS_DIR, SUMMARY_CSV
from wsi_pipeline.tissue import load_small, tissue_mask, cell_fractions
from wsi_pipeline.author_patches import author_patch_positions, coverage

PATCH = 256
THRESHOLDS = [0.3, 0.5, 0.7]
USE = 0.5                       # 2026-11-05 확정


def main():
    COORDS_DIR.mkdir(parents=True, exist_ok=True)
    done = set(pd.read_csv(SUMMARY_CSV, dtype={"pid": str})["pid"]) if SUMMARY_CSV.exists() else set()
    slides = sorted(WSI_DIR.glob("*.jpg"), key=lambda p: int(p.stem))
    t0 = time.time()

    for i, path in enumerate(slides, 1):
        pid = path.stem
        if pid in done:
            continue
        try:
            small, W, H = load_small(path)
            m, info = tissue_mask(small)
            frac = cell_fractions(m, W, H, PATCH)
            row = {"pid": pid, "width": W, "height": H, "tissue_pct": round((m > 0).mean() * 100, 1), **info}
            auth = author_patch_positions(pid, WSI_DIR, AUTHOR_PATCH_DIR)
            row["author_patches"] = len(auth)
            for t in THRESHOLDS:
                ours = {xy for xy, f in frac.items() if f >= t}
                row[f"n_{t}"] = len(ours)
                row[f"cov_{t}"] = round(np.mean([coverage(ax, ay, ours) >= 0.5 for ax, ay in auth]), 3) if auth else None
                if t == USE:
                    pd.DataFrame(sorted(ours), columns=["x", "y"]).to_csv(COORDS_DIR / f"{pid}.csv", index=False)
            row["error"] = ""
        except Exception as e:
            row = {"pid": pid, "error": str(e)}
        pd.DataFrame([row]).to_csv(SUMMARY_CSV, mode="a", header=not SUMMARY_CSV.exists(), index=False)
        if i % 100 == 0:
            print(f"{i}/{len(slides)} 완료, 경과 {(time.time() - t0) / 60:.1f}분")

    s = pd.read_csv(SUMMARY_CSV, dtype={"pid": str})
    print("\n===== 전체 요약 =====")
    print("처리:", len(s), "| 오류:", s["error"].notna().sum())
    for t in THRESHOLDS:
        print(f"기준 {t}: 패치 중앙값 {s[f'n_{t}'].median():.0f}장 | 포함률 평균 {s[f'cov_{t}'].mean() * 100:.0f}% | "
              f"포함률 50% 미만 슬라이드 {(s[f'cov_{t}'] < 0.5).sum()}개")
    print("잉크가 1% 이상인 슬라이드:", (s["ink_pct"] >= 1).sum(), "개")
    print("패치 20장 미만:", s[s[f"n_{USE}"] < 20]["pid"].tolist())
    print("포함률 낮은 슬라이드(기준 0.5, 50% 미만):", s[s["cov_0.5"] < 0.5]["pid"].tolist()[:30])


if __name__ == "__main__":
    main()

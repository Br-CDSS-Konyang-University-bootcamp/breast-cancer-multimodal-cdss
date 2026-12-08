"""TCGA 외부 검증 4단계: 조직 찾기 · 조각 좌표 (BCNB와 같은 배율 · 같은 규칙)

규칙 (2026-11-26, 결과를 보기 전에 정함)
- 목표 배율: outputs/tcga/check_scale/result.json의 target_mpp (TCGA 핵 크기를 자로 잰 BCNB 배율, 약 0.38 µm/px)
- 조각: 목표 배율 기준 256 × 256, 겹치지 않게, 조직 비율 ≥ 0.5 (BCNB와 같음). 조직 찾기도 BCNB v2 그대로
  (목표 배율의 1/16 썸네일에서 채도 + 잉크 제외).
- 수술 슬라이드는 생검보다 훨씬 커서, 조직 조각이 MAX_TILES(4,096, 학습 때 상한과 같음)를 넘으면 무작위로 MAX_TILES장만 쓴다.
  환자마다 시드를 고정(환자 ID의 crc32)해 다시 돌려도 같은 조각이 뽑힌다.
- 배율 정보가 없는 7장은 쓰지 않는다 (common.load_cohort).

출력: outputs/tcga/coords/{pid}.csv (x, y = level 0 왼쪽 위, size0 = level 0에서의 조각 크기)
      outputs/tcga/tiles_summary.csv (슬라이드별 조직 비율 · 잉크 · 조직 조각 수 · 쓴 조각 수)
이미 끝난 슬라이드는 건너뛴다 (중간에 멈춰도 다시 실행하면 이어서).
실행 (서버, CPU): python tcga/make_tiles.py --workers 8          # 시험: --limit 5
"""
import argparse
import json
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from tcga.common import TCGA_DIR, SlideReader, load_cohort, tissue_grid

MAX_TILES = 4096
COORDS = TCGA_DIR / "coords"
SUMMARY = TCGA_DIR / "tiles_summary.csv"


def one(pid, slide, mpp0, target):
    t0 = time.time()
    try:
        rd = SlideReader(slide)
        xy, size0, info = tissue_grid(rd, mpp0, target)
        rd.close()
        n = len(xy)
        if n > MAX_TILES:
            rng = np.random.default_rng(zlib.crc32(pid.encode()))
            xy = [xy[i] for i in sorted(rng.choice(n, MAX_TILES, replace=False))]
        pd.DataFrame(xy, columns=["x", "y"]).assign(size0=round(size0, 2)).to_csv(COORDS / f"{pid}.csv", index=False)
        return {"pid": pid, "mpp0": mpp0, "target_mpp": target, "size0": round(size0, 2), "n_tissue": n,
                "n_used": len(xy), **info, "sec": round(time.time() - t0), "error": ""}
    except BaseException as e:                     # 메시지가 빈 오류도 종류 이름은 남긴다
        import traceback
        where = traceback.extract_tb(e.__traceback__)[-1]
        return {"pid": pid, "error": f"{type(e).__name__}: {e} @ {Path(where.filename).name}:{where.lineno}"[:300]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mpp", type=float, default=None, help="목표 배율 직접 지정 (기본: check_scale 결과)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    target = args.mpp or json.load(open(TCGA_DIR / "check_scale" / "result.json"))["target_mpp"]
    COORDS.mkdir(parents=True, exist_ok=True)

    d = load_cohort()
    prev = pd.read_csv(SUMMARY) if SUMMARY.exists() else pd.DataFrame(columns=["pid", "n_tissue"])
    done = set(prev.loc[prev["n_tissue"].notna(), "pid"])      # 성공한 슬라이드만 건너뛰고, 실패한 것은 다시
    todo = d[~d["pid"].isin(done)]
    if args.limit:
        todo = todo.head(args.limit)
    print(f"목표 배율 {target} µm/px | 대상 {len(d)}명 중 남은 {len(todo)}명 | 작업자 {args.workers}")

    with ProcessPoolExecutor(args.workers) as ex:
        futs = [ex.submit(one, r.pid, r.slide, float(r.mpp_x), target) for r in todo.itertuples()]
        for k, f in enumerate(as_completed(futs), 1):
            row = f.result()
            pd.DataFrame([row]).to_csv(SUMMARY, mode="a", header=not SUMMARY.exists(), index=False)
            if k % 50 == 0 or k == len(futs):
                print(f"  {k}/{len(futs)}")

    s = pd.read_csv(SUMMARY).drop_duplicates("pid", keep="last")   # 다시 돌린 슬라이드는 마지막 결과
    ok = s[s["n_tissue"].notna()]
    bad = s[s["n_tissue"].isna()]
    print(f"\n완료 {len(ok)}장 | 실패 {len(bad)}장")
    if len(bad):
        print("실패 이유:", bad["error"].fillna("(기록 없음)").str.split(" @").str[0].value_counts().head(5).to_dict())
    print(f"조직 조각 중앙값 {ok['n_tissue'].median():.0f}장 (최소 {ok['n_tissue'].min():.0f}, 최대 {ok['n_tissue'].max():.0f}) | "
          f"{MAX_TILES}장 넘어 무작위로 줄인 슬라이드 {(ok['n_tissue'] > MAX_TILES).mean():.0%} | 쓴 조각 합계 {ok['n_used'].sum():,}장")
    print(f"조직 비율 중앙값 {ok['tissue_pct'].median():.1f}% | 잉크 1% 이상 {(ok['ink_pct'] >= 1).sum()}장 | 조각 20장 미만 {(ok['n_used'] < 20).sum()}장")
    print("저장:", COORDS, "·", SUMMARY)


if __name__ == "__main__":
    main()

"""슬라이드 썸네일 저장 — 결과 화면 왼쪽 그림 칸 (저위험 환자, 2026-11-19 결정)

- 저위험 환자는 히트맵을 그리지 않는다 (히트맵은 '위험이 없음'을 보여 주지 못해 오해를 준다).
  대신 판정에 쓴 슬라이드를 줄인 사진을 색 표시 없이 보여 준다.
- 히트맵과 같은 크기(1/16, wsi_pipeline.tissue.load_small)로 저장해, 나중에 같은 칸에 종양 추정 지도 등으로 바꾸기 쉽게 한다.
- 이미 있는 파일은 건너뛴다.

출력: outputs/thumbnail/{pid}.png  (BCNB 원본이 들어가므로 GitHub에 올리지 않는다, outputs/는 커밋 제외)

실행: python mil/thumbnails.py               # 테스트 세트
      python mil/thumbnails.py --split val
"""
import argparse
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, WSI_DIR
from baselines.baseline_clinical import load_split
from wsi_pipeline.tissue import load_small

Image.MAX_IMAGE_PIXELS = None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["train", "val", "test"], default="test")
    args = ap.parse_args()
    out = OUT_DIR / "thumbnail"
    out.mkdir(parents=True, exist_ok=True)
    pids = sorted([p for p, s in load_split().items() if s == args.split], key=int)
    done = 0
    for i, pid in enumerate(pids, 1):
        f = out / f"{pid}.png"
        if not f.exists():
            small, _, _ = load_small(WSI_DIR / f"{pid}.jpg")
            Image.fromarray(small).save(f)
            done += 1
        if i % 50 == 0:
            print(f"  {i}/{len(pids)}")
    print(f"{args.split}: {len(pids)}장 중 새로 저장 {done}장 | 저장 위치: {out}")


if __name__ == "__main__":
    main()

"""TCGA 외부 검증 공용: 슬라이드 읽기 · 조직 찾기 · 조각 격자

- BCNB와 같은 조직 찾기(wsi_pipeline.tissue v2: 채도 + 잉크 제외)를 쓰되, 썸네일을 '목표 배율의 1/16'로 만들어
  BCNB(원본 jpg의 1/16)와 같은 축척에서 판단한다.
- 조각은 목표 배율(target_mpp) 기준 256px. level 0(원본)에서는 256 × (target_mpp / 원래 mpp) 픽셀이다.
- 배율 정보(mpp)가 없는 슬라이드는 쓰지 않는다 (2026-11-26 규칙, 7장).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from wsi_pipeline.tissue import tissue_mask

TCGA_DIR = OUT_DIR / "tcga"
PATCH = 256
DOWN = 16           # BCNB와 같은 썸네일 축척 (목표 배율의 1/16)
USE = 0.5           # 조직 비율 기준 (BCNB와 같음)


def load_cohort():
    """대상 목록 + 슬라이드 정보 (배율이 있는 슬라이드만)"""
    coh = pd.read_csv(TCGA_DIR / "cohort.csv")
    info = pd.read_csv(TCGA_DIR / "slide_info.csv")[["pid", "mpp_x", "objective", "width", "height"]]
    d = coh.merge(info, on="pid")
    d["mpp_x"] = pd.to_numeric(d["mpp_x"], errors="coerce")
    return d[d["mpp_x"].notna()].reset_index(drop=True)


class SlideReader:
    """openslide를 PIL Image처럼 쓰기 (width · height · crop만, level 0 좌표)"""

    def __init__(self, path):
        import openslide
        self.s = openslide.OpenSlide(str(path))
        self.width, self.height = self.s.dimensions

    def crop(self, box):
        x0, y0, x1, y1 = map(int, box)
        return self.s.read_region((x0, y0), 0, (x1 - x0, y1 - y0)).convert("RGB")

    def read_patch(self, x, y, size0, out=PATCH):
        """level 0의 (x, y)에서 size0 × size0 영역을 out × out으로 (가장 알맞은 층에서 읽어 줄임)"""
        ds = size0 / out
        lv = self.s.get_best_level_for_downsample(ds)
        f = self.s.level_downsamples[lv]
        n = int(round(size0 / f))
        img = self.s.read_region((int(x), int(y)), lv, (n, n)).convert("RGB")
        return img.resize((out, out), Image.BILINEAR) if n != out else img

    def thumbnail(self, factor):
        """level 0을 1/factor로 줄인 썸네일 (numpy RGB)"""
        size = (max(1, int(self.width / factor)), max(1, int(self.height / factor)))
        return np.array(self.s.get_thumbnail(size).convert("RGB").resize(size))

    def close(self):
        self.s.close()


def tissue_grid(reader, mpp0, target_mpp):
    """목표 배율 256px 격자 중 조직 비율 ≥ USE인 칸의 level 0 왼쪽 위 좌표, 칸 크기(level 0 px), 정보"""
    f = target_mpp / mpp0                       # 목표 1px = level 0 f px
    size0 = PATCH * f
    small = reader.thumbnail(DOWN * f)          # 목표 배율의 1/16
    m, info = tissue_mask(small)
    p = PATCH // DOWN                           # 썸네일에서 한 칸 = 16px
    H, W = m.shape
    xy = [(int(round(j * size0)), int(round(i * size0)))
          for i in range(0, H // p) for j in range(0, W // p)
          if (m[i * p:(i + 1) * p, j * p:(j + 1) * p] > 0).mean() >= USE]
    return xy, size0, {**info, "tissue_pct": round((m > 0).mean() * 100, 1)}

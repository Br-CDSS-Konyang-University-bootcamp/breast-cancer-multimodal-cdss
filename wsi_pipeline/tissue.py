"""② 조직 영역 찾기 (v2, 2026-11-05 확정)

- 1/16 썸네일의 HSV 채도가 '배경 채도(중앙값) + margin'보다 높은 곳 = 조직
- 파란 · 초록 잉크와 거의 검은 부분은 제외
- v1(채도 + Otsu)은 잉크가 있으면 기준값이 치솟아 실제 조직을 놓쳤음
"""
import numpy as np
import cv2
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
DOWN = 16


def load_small(path, down=DOWN):
    """슬라이드를 1/down 크기로 빠르게 읽기 (JPEG draft 사용)"""
    img = Image.open(path)
    W, H = img.size
    img.draft("RGB", (W // down, H // down))
    small = np.array(img.convert("RGB").resize((W // down, H // down)))
    return small, W, H


def ink_mask(small):
    """파란 · 초록 잉크, 거의 검은 부분 찾기"""
    r, g, b = [small[:, :, i].astype(int) for i in range(3)]
    blue = (b - r) > 60                          # 파랑이 빨강보다 훨씬 강함 (H&E 보라는 해당 안 됨)
    green = ((g - r) > 20) & (g > b)             # 초록 잉크
    dark = small.max(axis=2) < 60                # 거의 검은색
    m = (blue | green | dark).astype(np.uint8) * 255
    m = cv2.dilate(m, np.ones((7, 7), np.uint8))  # 잉크 가장자리 번진 부분까지
    return m > 0


def tissue_mask(small, margin=10):
    """채도가 '배경 + margin'보다 높고 잉크가 아닌 곳 = 조직"""
    sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2HSV)[:, :, 1], (5, 5), 0)
    bg = float(np.median(sat))                   # 슬라이드 대부분이 배경 → 중앙값 ≈ 배경 채도
    thresh = bg + margin
    ink = ink_mask(small)
    m = ((sat > thresh) & ~ink).astype(np.uint8) * 255
    k = np.ones((5, 5), np.uint8)
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    return m, {"bg_sat": round(bg, 1), "thresh": round(thresh, 1), "ink_pct": round(ink.mean() * 100, 1)}


def cell_fractions(mask, W, H, patch=256, down=DOWN):
    """원본 해상도 기준 patch 크기 바둑판의 칸마다 조직 비율 계산"""
    p = patch // down
    return {
        (x, y): (mask[y // down : y // down + p, x // down : x // down + p] > 0).mean()
        for y in range(0, H - patch + 1, patch)
        for x in range(0, W - patch + 1, patch)
    }

"""몇 개 슬라이드에 조직 마스크(v2)를 적용해 그림으로 확인

- 초록 네모: 우리가 고른 패치 칸 (조직 비율 >= 0.5)
- 파란 네모: 원저자(BALNMP) 종양 패치
결과 그림: outputs/debug/mask_debug/{환자번호}_v2.png
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import WSI_DIR, AUTHOR_PATCH_DIR, DEBUG_DIR
from wsi_pipeline.tissue import load_small, tissue_mask, cell_fractions
from wsi_pipeline.author_patches import author_patch_positions, coverage

targets = ["8", "52", "125", "135", "220", "584", "618"]   # 확인할 슬라이드 번호
PATCH, down, USE = 256, 16, 0.5
out = DEBUG_DIR / "mask_debug"
out.mkdir(parents=True, exist_ok=True)

for pid in targets:
    small, W, H = load_small(WSI_DIR / f"{pid}.jpg")
    m, info = tissue_mask(small)
    ours = {xy for xy, f in cell_fractions(m, W, H, PATCH).items() if f >= USE}
    auth = author_patch_positions(pid, WSI_DIR, AUTHOR_PATCH_DIR)
    rate = np.mean([coverage(ax, ay, ours) >= 0.5 for ax, ay in auth]) * 100 if auth else float("nan")
    print(f"{pid}: 기준값 {info['thresh']} | 잉크 {info['ink_pct']}% | 조직 {(m > 0).mean() * 100:.1f}% | "
          f"패치 {len(ours)}장 | 원저자 종양 패치 {len(auth)}장, 포함률 {rate:.0f}%")

    p = PATCH // down
    vis = Image.fromarray(small)
    d = ImageDraw.Draw(vis)
    for x, y in ours:
        d.rectangle([x // down, y // down, x // down + p, y // down + p], outline=(0, 170, 0))
    for x, y in auth:
        d.rectangle([x // down, y // down, x // down + p, y // down + p], outline=(30, 80, 220), width=2)
    vis.save(out / f"{pid}_v2.png")
print("저장 위치:", out)

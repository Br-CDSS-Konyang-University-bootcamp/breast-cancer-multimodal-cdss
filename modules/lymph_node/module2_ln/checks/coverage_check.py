from pathlib import Path
from PIL import Image
import numpy as np
import cv2, json

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
pid = "1"
PATCH, down = 256, 16

# 1) 조직 마스크 (JPEG를 작게 읽어서 빠르게)
img = Image.open(root / "WSIs" / f"{pid}.jpg")
W, H = img.size
img.draft("RGB", (W // down, H // down))
small = np.array(img.convert("RGB").resize((W // down, H // down)))
sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2HSV)[:, :, 1], (5, 5), 0)
_, mask = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
k = np.ones((5, 5), np.uint8)
mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)

def select(min_tissue):
    p = PATCH // down
    out = set()
    for y in range(0, H - PATCH + 1, PATCH):
        for x in range(0, W - PATCH + 1, PATCH):
            cell = mask[y // down : y // down + p, x // down : x // down + p]
            if cell.size and (cell > 0).mean() >= min_tissue:
                out.add((x, y))
    return out

# 2) 원저자 패치 위치
ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
origins = {i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"]))
           for i, r in enumerate(ann["positive"])}
author = []
for f in (root / "patches" / pid).glob("*.jpg"):
    _, region, dx, dy = f.stem.split("_")
    author.append((origins[int(region)][0] + int(dx), origins[int(region)][1] + int(dy)))

# 3) 원저자 패치 면적 중 우리 선택 칸이 덮는 비율 (걸치는 칸 최대 4개 모두 확인)
def coverage(ax, ay, ours):
    covered = 0
    gx0, gy0 = (ax // PATCH) * PATCH, (ay // PATCH) * PATCH
    for gx in (gx0, gx0 + PATCH):
        for gy in (gy0, gy0 + PATCH):
            if (gx, gy) in ours:
                w = max(0, min(ax + PATCH, gx + PATCH) - max(ax, gx))
                h = max(0, min(ay + PATCH, gy + PATCH) - max(ay, gy))
                covered += w * h
    return covered / PATCH**2

for t in [0.7, 0.5, 0.3]:
    ours = select(t)
    covs = [coverage(ax, ay, ours) for ax, ay in author]
    hit = sum(c >= 0.5 for c in covs)
    print(f"기준 {t}: 패치 {len(ours)}장 | 원저자 종양 패치 {len(author)}장 중 "
          f"절반 이상 덮인 것 {hit}장 ({hit/len(author)*100:.0f}%) | 평균 덮인 면적 {np.mean(covs)*100:.0f}%")
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
import cv2

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
pid = "1"
PATCH = 256
MIN_TISSUE = 0.7          # 패치의 70% 이상이 조직일 때만 사용 (원저자: 빈 공간 30% 초과면 버림)

img = Image.open(root / "WSIs" / f"{pid}.jpg").convert("RGB")
W, H = img.size

# 1) 작게 줄인 이미지로 조직 찾기 (1/16 크기)
down = 16
small = np.array(img.resize((W // down, H // down)))
hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
sat = cv2.GaussianBlur(hsv[:, :, 1], (5, 5), 0)                 # 채도(색이 진한 정도)
_, mask = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)   # Otsu: 기준값 자동 결정
kernel = np.ones((5, 5), np.uint8)
mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)           # 작은 먼지 점 지우기
mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)          # 조직 안 작은 구멍 메우기
print("조직 비율(슬라이드 전체 중):", round((mask > 0).mean() * 100, 1), "%")

# 2) 원본 해상도 기준 256 바둑판 중 조직이 70% 이상인 칸만 고르기
coords = []
p = PATCH // down                                               # 작은 이미지에서 한 칸 크기 (=16)
for y in range(0, H - PATCH + 1, PATCH):
    for x in range(0, W - PATCH + 1, PATCH):
        cell = mask[y // down : y // down + p, x // down : x // down + p]
        if cell.size and (cell > 0).mean() >= MIN_TISSUE:
            coords.append((x, y))
print("선택된 패치 수:", len(coords), "(원저자 종양 영역 패치는 26장)")

# 3) 확인용 그림: 조직 마스크 + 선택된 패치 위치(초록)
vis = Image.fromarray(small)
draw = ImageDraw.Draw(vis)
for x, y in coords:
    draw.rectangle([x // down, y // down, x // down + p, y // down + p], outline=(0, 170, 0))
vis.save(root / f"tissue_{pid}.png")
Image.fromarray(mask).save(root / f"mask_{pid}.png")

# 4) 패치 샘플 몇 장만 실제로 잘라 보기
sample_dir = root / "patch_samples"
sample_dir.mkdir(exist_ok=True)
for i, (x, y) in enumerate(coords[:: max(1, len(coords) // 8)][:8]):
    img.crop((x, y, x + PATCH, y + PATCH)).save(sample_dir / f"{pid}_{x}_{y}.png")
print("저장: tissue_1.png, mask_1.png, patch_samples 폴더")

# 5) 원저자 종양 패치 26장 중 몇 장이 우리 선택에 포함되는지 (절반 이상 겹치면 포함)
import json
ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
origins = {i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"]))
           for i, r in enumerate(ann["positive"])}

ours = set(coords)
hit, total = 0, 0
for f in (root / "patches" / pid).glob("*.jpg"):
    _, region, dx, dy = f.stem.split("_")
    ax, ay = origins[int(region)][0] + int(dx), origins[int(region)][1] + int(dy)
    total += 1
    # 원저자 패치와 가장 많이 겹치는 우리 칸 찾기
    gx, gy = round(ax / PATCH) * PATCH, round(ay / PATCH) * PATCH
    overlap = max(0, PATCH - abs(ax - gx)) * max(0, PATCH - abs(ay - gy)) / PATCH**2
    if (gx, gy) in ours and overlap >= 0.5:
        hit += 1
print(f"기준 {MIN_TISSUE}: 원저자 종양 패치 {total}장 중 {hit}장 포함 ({hit/total*100:.0f}%)")
from pathlib import Path
from PIL import Image
import numpy as np
import cv2

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")

# 0) 1번 환자 패치 이름 몇 개 보기 (이름 규칙 파악용)
names = sorted(p.name for p in (root / "patches" / "1").glob("*.jpg"))
print("1번 환자 패치 수:", len(names))
print("이름 예시:", names[:8], "...", names[-3:])

# 1) 슬라이드와 원저자 패치 읽기 (흑백으로 비교)
wsi = np.array(Image.open(root / "WSIs" / "1.jpg").convert("L"))
patch = np.array(Image.open(root / "patches" / "1" / "1_0_0_0.jpg").convert("L"))
H, W = wsi.shape
print("슬라이드 크기:", W, "x", H)

# 2) 두 가지 가설을 각각 시험
#    가설 A: 원저자는 원본 그대로 256x256을 잘랐다
#    가설 B: 원저자는 512x512를 잘라 256으로 줄였다 (= 절반 축소)
k = 4                                           # 빠르게 찾으려고 일단 1/4로 줄여서 대략 위치 찾기
small = cv2.resize(wsi, (W // k, H // k), interpolation=cv2.INTER_AREA)

for label, region in [("A: 원본 그대로", 256), ("B: 절반 축소", 512)]:
    t = cv2.resize(patch, (region // k, region // k), interpolation=cv2.INTER_AREA)
    res = cv2.matchTemplate(small, t, cv2.TM_CCOEFF_NORMED)
    _, score_coarse, _, (x, y) = cv2.minMaxLoc(res)

    # 3) 찾은 근처를 원본 해상도에서 정밀하게 다시 찾기
    x0, y0 = max(0, x * k - 64), max(0, y * k - 64)
    x1, y1 = min(W, x * k + region + 64), min(H, y * k + region + 64)
    window = wsi[y0:y1, x0:x1]
    t_full = cv2.resize(patch, (region, region), interpolation=cv2.INTER_CUBIC) if region != 256 else patch
    res2 = cv2.matchTemplate(window, t_full, cv2.TM_CCOEFF_NORMED)
    _, score, _, (dx, dy) = cv2.minMaxLoc(res2)
    print(f"{label}: 일치 점수 {score:.3f}  위치 (x={x0 + dx}, y={y0 + dy})")
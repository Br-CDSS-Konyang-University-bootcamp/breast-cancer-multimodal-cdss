from pathlib import Path
from PIL import Image, ImageDraw
import json

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
pid = "1"                                   # 다른 환자를 보려면 번호만 바꾸기

img = Image.open(root / "WSIs" / f"{pid}.jpg").convert("RGB")
W, H = img.size
scale = 2000 / max(W, H)                    # 긴 쪽을 2000픽셀로 줄이기
thumb = img.resize((int(W * scale), int(H * scale)))
draw = ImageDraw.Draw(thumb)

ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))

# 1) 종양 영역(빨강) 그리기, 영역마다 감싸는 사각형의 왼쪽 위 좌표 기억
origins = {}
for i, region in enumerate(ann["positive"]):
    pts = [(x * scale, y * scale) for x, y in region["vertices"]]
    draw.line(pts + [pts[0]], fill=(220, 30, 30), width=3)
    xs = [x for x, _ in region["vertices"]]
    ys = [y for _, y in region["vertices"]]
    origins[i] = (min(xs), min(ys))
    draw.text((min(xs) * scale, min(ys) * scale - 14), str(i), fill=(220, 30, 30))

# 2) 원저자 패치 위치(파랑) 그리기: 이름 = 환자_영역_가로_세로
n = 0
for p in (root / "patches" / pid).glob("*.jpg"):
    _, region, dx, dy = p.stem.split("_")
    ox, oy = origins[int(region)]
    x, y = ox + int(dx), oy + int(dy)
    draw.rectangle([x * scale, y * scale, (x + 256) * scale, (y + 256) * scale],
                   outline=(30, 80, 220), width=2)
    n += 1

out = root / f"overlay_{pid}.png"
thumb.save(out)
print(f"종양 영역 {len(ann['positive'])}개, 원저자 패치 {n}개 표시 → {out}")
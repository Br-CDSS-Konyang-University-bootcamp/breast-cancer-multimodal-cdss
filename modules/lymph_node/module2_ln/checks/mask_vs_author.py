from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np, cv2, json

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
targets = ["1022", "907", "905", "1002"]
PATCH, down = 256, 16
out = root / "mask_debug"; out.mkdir(exist_ok=True)

for pid in targets:
    img = Image.open(root / "WSIs" / f"{pid}.jpg"); W, H = img.size
    img.draft("RGB", (W // down, H // down))
    small = np.array(img.convert("RGB").resize((W // down, H // down)))
    sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2HSV)[:, :, 1], (5, 5), 0)
    otsu_t, m = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = np.ones((5, 5), np.uint8)
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)

    ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
    org = {i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"]))
           for i, r in enumerate(ann["positive"])}
    auth = []
    for f in (root / "patches" / pid).glob("*.jpg"):
        _, reg, dx, dy = f.stem.split("_")
        auth.append((org[int(reg)][0] + int(dx), org[int(reg)][1] + int(dy)))

    # 원저자 패치 자리의 채도 · 마스크 비율
    p = PATCH // down
    sats = [sat[y//down:y//down+p, x//down:x//down+p].mean() for x, y in auth]
    fracs = [(m[y//down:y//down+p, x//down:x//down+p] > 0).mean() for x, y in auth]
    print(f"{pid}: Otsu 기준값 {otsu_t:.0f} | 배경 채도 {np.median(sat):.0f} | "
          f"원저자 패치 자리 채도 평균 {np.mean(sats):.0f} | 그 자리의 마스크 조직 비율 평균 {np.mean(fracs)*100:.0f}%")

    # 그림: 썸네일 + 선택 칸(초록) + 주석(빨강) + 원저자 패치(파랑)
    vis = Image.fromarray(small); d = ImageDraw.Draw(vis)
    for y in range(0, H - PATCH + 1, PATCH):
        for x in range(0, W - PATCH + 1, PATCH):
            if (m[y//down:y//down+p, x//down:x//down+p] > 0).mean() >= 0.5:
                d.rectangle([x//down, y//down, x//down+p, y//down+p], outline=(0, 170, 0))
    for r in ann["positive"]:
        pts = [(x / down, y / down) for x, y in r["vertices"]]
        d.line(pts + [pts[0]], fill=(220, 30, 30), width=2)
    for x, y in auth:
        d.rectangle([x//down, y//down, x//down+p, y//down+p], outline=(30, 80, 220), width=2)
    vis.save(out / f"{pid}_overlay.png")
    Image.fromarray(m).save(out / f"{pid}_mask.png")
print("저장 위치:", out)
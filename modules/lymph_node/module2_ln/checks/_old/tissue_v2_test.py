from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np, json
from tissue import load_small, tissue_mask

root = Path(r"C:\workspace\BCNB")
targets = ["8", "52", "125", "135", "220", "584", "618"]
PATCH, down = 256, 16
out = root / "mask_debug"; out.mkdir(exist_ok=True)

for pid in targets:
    small, W, H = load_small(root / "WSIs" / f"{pid}.jpg")
    m, info = tissue_mask(small)
    p = PATCH // down
    ours = {(x, y) for y in range(0, H - PATCH + 1, PATCH) for x in range(0, W - PATCH + 1, PATCH)
            if (m[y//down:y//down+p, x//down:x//down+p] > 0).mean() >= 0.5}

    ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
    org = {i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"])) for i, r in enumerate(ann["positive"])}
    auth = []
    for f in (root / "patches" / pid).glob("*.jpg"):
        _, reg, dx, dy = f.stem.split("_")
        if int(reg) in org:
            auth.append((org[int(reg)][0] + int(dx), org[int(reg)][1] + int(dy)))

    def cov(ax, ay):
        c = 0
        for gx in ((ax // PATCH) * PATCH, (ax // PATCH + 1) * PATCH):
            for gy in ((ay // PATCH) * PATCH, (ay // PATCH + 1) * PATCH):
                if (gx, gy) in ours:
                    c += max(0, min(ax+PATCH, gx+PATCH) - max(ax, gx)) * max(0, min(ay+PATCH, gy+PATCH) - max(ay, gy))
        return c / PATCH**2
    rate = np.mean([cov(*a) >= 0.5 for a in auth]) * 100 if auth else float("nan")
    print(f"{pid}: 기준값 {info['thresh']} | 잉크 {info['ink_pct']}% | 조직 {(m>0).mean()*100:.1f}% | "
          f"패치 {len(ours)}장 | 원저자 종양 패치 포함률 {rate:.0f}%")

    vis = Image.fromarray(small); d = ImageDraw.Draw(vis)
    for x, y in ours:
        d.rectangle([x//down, y//down, x//down+p, y//down+p], outline=(0, 170, 0))
    for x, y in auth:
        d.rectangle([x//down, y//down, x//down+p, y//down+p], outline=(30, 80, 220), width=2)
    vis.save(out / f"{pid}_v2.png")
print("저장 위치:", out)
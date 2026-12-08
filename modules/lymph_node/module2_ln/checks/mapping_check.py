from pathlib import Path
from PIL import Image
import numpy as np, cv2, json, re

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
targets = ["1", "1022", "1002", "928", "907", "917", "905", "906", "886", "971", "260", "220"]
PATCH, MARGIN, N_TEST = 256, 64, 10       # 슬라이드당 원저자 패치 10장으로 시험

def bbox_min(r):
    return min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"])

for pid in targets:
    ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
    regions = ann["positive"]
    by_index = {i: bbox_min(r) for i, r in enumerate(regions)}
    by_name = {}
    for r in regions:
        m = re.search(r"(\d+)\s*$", str(r.get("name", "")))
        if m:
            by_name[int(m.group(1))] = bbox_min(r)

    print(f"\n===== {pid} =====")
    print("주석 이름(목록 순서대로):", [r.get("name") for r in regions][:12])

    arr = np.array(Image.open(root / "WSIs" / f"{pid}.jpg").convert("L"))
    H, W = arr.shape
    patches = sorted((root / "patches" / pid).glob("*.jpg"))[:N_TEST]

    for label, mapping in [("순서 기준", by_index), ("이름 기준", by_name)]:
        scores = []
        for f in patches:
            _, reg, dx, dy = f.stem.split("_")
            if int(reg) not in mapping:
                continue
            ox, oy = mapping[int(reg)]
            x, y = ox + int(dx), oy + int(dy)
            x0, y0 = max(0, x - MARGIN), max(0, y - MARGIN)
            win = arr[y0 : min(H, y + PATCH + MARGIN), x0 : min(W, x + PATCH + MARGIN)]
            if win.shape[0] < PATCH or win.shape[1] < PATCH:
                scores.append(0.0); continue
            t = np.array(Image.open(f).convert("L"))
            scores.append(cv2.minMaxLoc(cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED))[1])
        if scores:
            print(f"  {label}: 원저자 패치 {len(scores)}장 | 점수 중앙값 {np.median(scores):.2f} | "
                  f"0.8 이상 {sum(s >= 0.8 for s in scores)}장")
    del arr
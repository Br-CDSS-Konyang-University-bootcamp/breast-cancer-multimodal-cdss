from pathlib import Path
import numpy as np, pandas as pd, json, time
from tissue import load_small, tissue_mask

root = Path(r"C:\workspace\BCNB")
out_dir = root / "coords_v2"; out_dir.mkdir(exist_ok=True)
summary_path = root / "summary_v2.csv"
PATCH, down = 256, 16
THRESHOLDS, USE = [0.3, 0.5, 0.7], 0.5

def author_patches(pid):
    jf, pdir = root / "WSIs" / f"{pid}.json", root / "patches" / pid
    if not jf.exists() or not pdir.exists():
        return []
    ann = json.loads(jf.read_text(encoding="utf-8"))
    org = {i: (min(x for x, _ in r["vertices"]), min(y for _, y in r["vertices"])) for i, r in enumerate(ann.get("positive", []))}
    res = []
    for f in pdir.glob("*.jpg"):
        p = f.stem.split("_")
        if len(p) == 4 and int(p[1]) in org:
            res.append((org[int(p[1])][0] + int(p[2]), org[int(p[1])][1] + int(p[3])))
    return res

def coverage(ax, ay, ours):
    c = 0
    for gx in ((ax // PATCH) * PATCH, (ax // PATCH + 1) * PATCH):
        for gy in ((ay // PATCH) * PATCH, (ay // PATCH + 1) * PATCH):
            if (gx, gy) in ours:
                c += max(0, min(ax+PATCH, gx+PATCH) - max(ax, gx)) * max(0, min(ay+PATCH, gy+PATCH) - max(ay, gy))
    return c / PATCH**2

done = set(pd.read_csv(summary_path, dtype={"pid": str})["pid"]) if summary_path.exists() else set()
slides = sorted((root / "WSIs").glob("*.jpg"), key=lambda p: int(p.stem))
t0 = time.time()
for i, path in enumerate(slides, 1):
    pid = path.stem
    if pid in done:
        continue
    try:
        small, W, H = load_small(path)
        m, info = tissue_mask(small)
        p = PATCH // down
        frac = {(x, y): (m[y//down:y//down+p, x//down:x//down+p] > 0).mean()
                for y in range(0, H - PATCH + 1, PATCH) for x in range(0, W - PATCH + 1, PATCH)}
        row = {"pid": pid, "width": W, "height": H, "tissue_pct": round((m > 0).mean() * 100, 1), **info}
        auth = author_patches(pid); row["author_patches"] = len(auth)
        for t in THRESHOLDS:
            ours = {xy for xy, f in frac.items() if f >= t}
            row[f"n_{t}"] = len(ours)
            row[f"cov_{t}"] = round(np.mean([coverage(ax, ay, ours) >= 0.5 for ax, ay in auth]), 3) if auth else None
            if t == USE:
                pd.DataFrame(sorted(ours), columns=["x", "y"]).to_csv(out_dir / f"{pid}.csv", index=False)
        row["error"] = ""
    except Exception as e:
        row = {"pid": pid, "error": str(e)}
    pd.DataFrame([row]).to_csv(summary_path, mode="a", header=not summary_path.exists(), index=False)
    if i % 100 == 0:
        print(f"{i}/{len(slides)} 완료, 경과 {(time.time() - t0) / 60:.1f}분")

s = pd.read_csv(summary_path, dtype={"pid": str})
print("\n===== 전체 요약 (v2) =====")
print("처리:", len(s), "| 오류:", s["error"].notna().sum())
for t in THRESHOLDS:
    print(f"기준 {t}: 패치 중앙값 {s[f'n_{t}'].median():.0f}장 | 포함률 평균 {s[f'cov_{t}'].mean()*100:.0f}% | "
          f"포함률 50% 미만 슬라이드 {(s[f'cov_{t}'] < 0.5).sum()}개")
print("잉크가 1% 이상인 슬라이드:", (s["ink_pct"] >= 1).sum(), "개")
print("패치 20장 미만:", s[s[f"n_{USE}"] < 20]["pid"].tolist())
print("포함률 낮은 슬라이드(기준 0.5, 50% 미만):", s[s["cov_0.5"] < 0.5]["pid"].tolist()[:30])
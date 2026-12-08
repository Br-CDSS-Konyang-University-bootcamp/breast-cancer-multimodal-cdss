from pathlib import Path
from PIL import Image
import numpy as np, pandas as pd, cv2

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
PATCH, down = 256, 16

# 1) 의심 슬라이드 목록
s = pd.read_csv(root / "summary.csv", dtype={"pid": str})
sus = s[(s["tissue_pct"] < 3) | ((s["author_patches"] > 0) & (s["cov_0.5"] < 0.6))]
print(f"의심 슬라이드 {len(sus)}개")
print(sus[["pid", "tissue_pct", "n_0.5", "author_patches", "cov_0.5"]].sort_values("cov_0.5").to_string(index=False))
print("\n전체 조직 비율 분포:", s["tissue_pct"].describe()[["min", "25%", "50%", "75%"]].round(1).to_dict())

# 2) 803번에서 기존 방식 vs 완화 방식 비교
pid = "803"
img = Image.open(root / "WSIs" / f"{pid}.jpg"); W, H = img.size
img.draft("RGB", (W // down, H // down))
small = np.array(img.convert("RGB").resize((W // down, H // down)))
sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2HSV)[:, :, 1], (5, 5), 0)
k = np.ones((5, 5), np.uint8)

otsu_t, m_otsu = cv2.threshold(sat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
bg = np.median(sat)                                     # 슬라이드 대부분이 배경이므로 중앙값 ≈ 배경 채도
loose_t = bg + 8                                        # 배경보다 '조금이라도' 색이 있으면 조직
_, m_loose = cv2.threshold(sat, loose_t, 255, cv2.THRESH_BINARY)

print(f"\n803번 배경 채도 {bg:.0f} | Otsu 기준값 {otsu_t:.0f} | 완화 기준값 {loose_t:.0f}")
for name, m in [("기존(Otsu)", m_otsu), ("완화", m_loose)]:
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    p = PATCH // down
    n = sum((m[y//down:y//down+p, x//down:x//down+p] > 0).mean() >= 0.5
            for y in range(0, H - PATCH + 1, PATCH) for x in range(0, W - PATCH + 1, PATCH))
    print(f"{name}: 조직 비율 {(m > 0).mean()*100:.1f}% | 패치 {n}장")
    Image.fromarray(m).save(root / f"mask_{pid}_{'otsu' if name.startswith('기존') else 'loose'}.png")
print("저장: mask_803_otsu.png, mask_803_loose.png")
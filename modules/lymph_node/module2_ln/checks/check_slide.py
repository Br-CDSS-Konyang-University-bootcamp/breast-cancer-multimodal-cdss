from pathlib import Path
from PIL import Image
import pandas as pd

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
pid = "803"

s = pd.read_csv(root / "summary.csv", dtype={"pid": str})
print(s[s["pid"] == pid].T)                     # 803번 요약 한눈에 보기

img = Image.open(root / "WSIs" / f"{pid}.jpg")
W, H = img.size
img.draft("RGB", (W // 16, H // 16))
img.convert("RGB").resize((W // 16, H // 16)).save(root / f"thumb_{pid}.png")
print("썸네일 저장:", root / f"thumb_{pid}.png")
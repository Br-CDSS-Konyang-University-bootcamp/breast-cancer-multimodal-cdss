from pathlib import Path
from PIL import Image
import numpy as np, cv2, json

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
targets = ["1", "1022", "1002", "928", "907", "917", "905", "906", "886", "971", "346", "260", "220"]  # 1번은 정상 비교용
k = 4                                                     # 1/4로 줄여서 빠르게 찾기

for pid in targets:
    img = Image.open(root / "WSIs" / f"{pid}.jpg"); W, H = img.size
    ann = json.loads((root / "WSIs" / f"{pid}.json").read_text(encoding="utf-8"))
    xs = [x for r in ann["positive"] for x, _ in r["vertices"]]
    ys = [y for r in ann["positive"] for _, y in r["vertices"]]
    names = sorted(p.name for p in (root / "patches" / pid).glob("*.jpg"))

    # 1) 주석 좌표 범위 vs 이미지 크기
    print(f"\n===== {pid} =====")
    print(f"이미지 {W} x {H} | 주석 x {min(xs)}–{max(xs)}, y {min(ys)}–{max(ys)} | "
          f"주석이 이미지 밖? {'예' if max(xs) > W or max(ys) > H else '아니오'}")
    print("원저자 패치 이름 예시:", names[:3])

    # 2) 원저자 패치 한 장이 어떤 확대 정도에서 가장 잘 맞는지
    img.draft("L", (W // k, H // k))
    small = np.array(img.convert("L").resize((W // k, H // k)))
    patch = np.array(Image.open(root / "patches" / pid / names[0]).convert("L"))
    for label, size in [("0.5배(우리 이미지가 원본의 절반)", 128), ("1배(같음)", 256), ("2배", 512)]:
        t = cv2.resize(patch, (max(8, size // k), max(8, size // k)), interpolation=cv2.INTER_AREA)
        if t.shape[0] >= small.shape[0] or t.shape[1] >= small.shape[1]:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(small, t, cv2.TM_CCOEFF_NORMED))
        print(f"  {label}: 점수 {score:.2f}, 위치 ({x * k}, {y * k})")
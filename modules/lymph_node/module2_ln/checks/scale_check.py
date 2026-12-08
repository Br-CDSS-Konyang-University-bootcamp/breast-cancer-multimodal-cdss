from pathlib import Path
from PIL import Image
import shutil

Image.MAX_IMAGE_PIXELS = None
root = Path(r"C:\workspace\BCNB")
out = root / "scale_check"
out.mkdir(exist_ok=True)
print("1) 폴더 만들기 완료:", out)

# 우리 조각: 1번 슬라이드 원본에서 그대로 자르기
img = Image.open(root / "WSIs" / "1.jpg").convert("RGB")
w, h = img.size
cx, cy = w // 2, h // 2          # 흰 배경이 나오면 이 숫자를 바꿔서 조직이 있는 곳으로
img.crop((cx - 128, cy - 128, cx + 128, cy + 128)).save(out / "ours_256.png")
img.crop((cx - 512, cy - 512, cx + 512, cy + 512)).save(out / "ours_1024.png")
print("2) 우리 조각 저장 완료: ours_256.png, ours_1024.png")

# 원저자 패치: patches 폴더 구조 확인 후 한 장 복사
print("3) patches 폴더 안 첫 항목들:")
for p in list((root / "patches").iterdir())[:5]:
    print("   ", p.name, "(폴더)" if p.is_dir() else "(파일)")

found = None
for p in (root / "patches").rglob("*"):
    if p.is_file() and p.suffix.lower() in [".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"]:
        found = p
        break

if found:
    shutil.copy(found, out / ("author_" + found.name))
    print("4) 원저자 패치 복사 완료:", found)
    print("   원저자 패치 크기:", Image.open(found).size)
else:
    print("4) patches 폴더에서 이미지 파일을 못 찾았습니다. 위 3)의 출력 결과를 알려 주세요.")
from pathlib import Path
from PIL import Image
import json

Image.MAX_IMAGE_PIXELS = None   # 아주 큰 이미지를 막는 기본 제한 해제
root = Path(r"C:\workspace\BCNB")

# 1. 슬라이드 한 장 열기
jpgs = sorted((root / "WSIs").glob("*.jpg"))
img_path = jpgs[0]
img = Image.open(img_path)
print("파일:", img_path.name)
print("크기(가로 x 세로):", img.size)
print("메타데이터:", img.info.keys())   # 배율·해상도 정보가 있는지
print("dpi:", img.info.get("dpi"))

# 2. 썸네일 저장 (원본은 너무 커서 작게 줄여 확인)
thumb = img.copy()
thumb.thumbnail((2000, 2000))
thumb.save(root / "thumb_sample.png")
print("썸네일 저장 완료: thumb_sample.png")

# 3. 같은 이름의 주석 파일(.json)이 있으면 구조 확인
ann_path = img_path.with_suffix(".json")
if ann_path.exists():
    ann = json.loads(ann_path.read_text(encoding="utf-8"))
    print("주석 최상위 구조:", type(ann), list(ann.keys())[:10] if isinstance(ann, dict) else len(ann))
else:
    print("같은 이름의 json 없음 → WSIs 폴더 구성을 다시 확인")

# 4. 분할 목록 파일들 보기
for f in sorted((root / "dataset-splitting").iterdir()):
    print(f.name, "→", f.read_text(encoding="utf-8").splitlines()[:3])
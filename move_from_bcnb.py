"""C:\\workspace\\BCNB 에 흩어진 코드 · 결과물을 이 저장소로 옮기는 일회용 스크립트

1) 그대로 실행 (DRY_RUN = True) → 옮길 목록만 확인
2) DRY_RUN = False 로 바꿔 다시 실행 → 실제로 옮김
3) 끝나면 이 파일은 지워도 됨
"""
from pathlib import Path
import shutil

DRY_RUN = False

src = Path(r"C:\workspace\BCNB")                    # 원본 데이터 폴더
repo = Path(__file__).resolve().parent              # 이 저장소 폴더

plan = {
    # 새 저장소에 새 버전이 있으므로, 옛 버전은 기록용으로만 보관
    repo / "checks" / "_old": ["tissue.py", "batch_coords.py", "tissue_v2_test.py"],
    # 탐색 · 확인용 코드
    repo / "checks": ["slide_check.py", "scale_check.py", "match_check.py", "annotaion_check.py",
                      "overlay_check.py", "tissue_check.py", "coverage_check.py", "check_slide.py",
                      "low_tissue_check.py", "scale_diagnose.py", "mapping_check.py",
                      "mask_vs_author.py", "organize.py"],
    # 최종 결과물
    repo / "outputs": ["coords_v2", "summary_v2.csv"],
    # 옛 결과물 (v1, 잉크 문제 있음 → 사용하지 않음)
    repo / "outputs" / "archive_v1": ["coords", "summary.csv"],
    # 확인용 그림
    repo / "outputs" / "debug": ["mask_debug", "scale_check", "patch_samples",
                                 "mask_1.png", "mask_803_loose.png", "mask_803_otsu.png",
                                 "overlay_1.png", "thumb_803.png", "thumb_sample.png", "tissue_1.png"],
}

for dest, names in plan.items():
    for name in names:
        s = src / name
        if not s.exists():
            print(f"  (없음, 건너뜀) {name}")
            continue
        target = dest / name
        if target.exists():
            print(f"  (이미 있음, 건너뜀) {target}")
            continue
        print(f"{'[미리보기]' if DRY_RUN else '[이동]'} {name}  →  {dest}")
        if not DRY_RUN:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(s), str(target))

cache = src / "__pycache__"
if cache.exists():
    print(f"{'[미리보기]' if DRY_RUN else '[삭제]'} __pycache__ (자동 생성 폴더)")
    if not DRY_RUN:
        shutil.rmtree(cache)

print("\n정리 후 BCNB에 남는 항목 (원본 데이터 5개만 남아야 정상):")
moved = {n for names in plan.values() for n in names} | {"__pycache__"}
for p in sorted(src.iterdir()):
    if p.name not in moved:
        print("  ", p.name)

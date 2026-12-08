"""경로 설정을 한곳에 모은 파일.

다른 컴퓨터(서버 등)에서 쓸 때는 이 파일의 경로만 바꾸거나,
환경변수 BCNB_DATA_DIR / MODULE2_OUT_DIR 를 지정하면 된다.
"""
import os
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent

# 원본 BCNB 데이터 (저장소 밖, GitHub에 올리지 않음)
DATA_DIR = Path(os.environ.get("BCNB_DATA_DIR", r"C:\workspace\BCNB"))

# 결과물 (저장소 안이지만 .gitignore로 제외)
OUT_DIR = Path(os.environ.get("MODULE2_OUT_DIR", REPO_DIR / "outputs"))

# 자주 쓰는 하위 경로
WSI_DIR = DATA_DIR / "WSIs"
AUTHOR_PATCH_DIR = DATA_DIR / "patches"
SPLIT_DIR = DATA_DIR / "dataset-splitting"
CLINICAL_XLSX = DATA_DIR / "patient-clinical-data.xlsx"

COORDS_DIR = OUT_DIR / "coords_v2"
SUMMARY_CSV = OUT_DIR / "summary_v2.csv"
DEBUG_DIR = OUT_DIR / "debug"

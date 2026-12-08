"""TCGA 외부 검증 2단계: 슬라이드 정보 확인 (배율 · 크기 · 층)

TCGA .svs는 파일 안에 배율(µm/px)이 적혀 있다. 모듈 2는 BCNB 조각(256px, 배율 미상, 핵 크기로 약 0.6 µm/px 추정)으로
학습했으므로, 3단계에서 TCGA를 BCNB와 같은 배율로 줄여 자르려면 슬라이드마다 원래 배율을 알아야 한다.

출력: outputs/tcga/slide_info.csv (pid, mpp_x, mpp_y, objective, width, height, levels, downsamples, size_gb)
      배율이 없는 슬라이드는 따로 알려 준다 (이후 단계에서 제외하거나 대물렌즈 배율로 추정).
실행: python tcga/slide_info.py            (CPU, 파일 머리글만 읽어 몇 분)
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR


def main():
    import openslide
    coh = pd.read_csv(OUT_DIR / "tcga" / "cohort.csv")
    rows = []
    for i, r in enumerate(coh.itertuples(), 1):
        row = {"pid": r.pid, "size_gb": round(Path(r.slide).stat().st_size / 1e9, 2)}
        try:
            s = openslide.OpenSlide(r.slide)
            p = s.properties
            row.update(mpp_x=p.get(openslide.PROPERTY_NAME_MPP_X), mpp_y=p.get(openslide.PROPERTY_NAME_MPP_Y),
                       objective=p.get(openslide.PROPERTY_NAME_OBJECTIVE_POWER),
                       width=s.dimensions[0], height=s.dimensions[1], levels=s.level_count,
                       downsamples=";".join(f"{x:.1f}" for x in s.level_downsamples))
            s.close()
        except Exception as e:                       # 깨진 파일은 기록만 하고 넘어감
            row["error"] = str(e)[:120]
        rows.append(row)
        if i % 100 == 0:
            print(f"  {i}/{len(coh)}")
    d = pd.DataFrame(rows)
    d.to_csv(OUT_DIR / "tcga" / "slide_info.csv", index=False)

    mpp = pd.to_numeric(d["mpp_x"], errors="coerce")
    print(f"\n슬라이드 {len(d)}장 | 열지 못함 {int(d['error'].notna().sum()) if 'error' in d else 0}장 | 배율 정보 없음 {int(mpp.isna().sum())}장")
    print("배율(µm/px) 분포:", mpp.round(3).value_counts().head(6).to_dict())
    print("대물렌즈 배율:", d["objective"].value_counts(dropna=False).head(5).to_dict())
    print(f"크기 중앙값 {int(d['width'].median())} × {int(d['height'].median())} px | 파일 중앙값 {d['size_gb'].median():.2f} GB")
    print("저장:", OUT_DIR / "tcga" / "slide_info.csv")


if __name__ == "__main__":
    main()

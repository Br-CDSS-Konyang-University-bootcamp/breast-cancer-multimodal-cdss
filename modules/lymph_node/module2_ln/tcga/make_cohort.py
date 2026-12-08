"""TCGA 외부 검증 1단계: 대상 목록 (환자마다 슬라이드 1장 + 림프절 라벨)

입력
- 임상 표: 팀 저장소의 tcga_brca_merged.csv (GDC Biotab + cBioPortal, 환자당 1줄). 기본 위치 outputs/tcga/tcga_brca_merged.csv
- 슬라이드: 모듈 1이 서버에 받은 진단 슬라이드(.svs) 폴더 3곳 (SLIDE_DIRS). 파일 이름 앞 12글자 = 환자 ID (TCGA-XX-XXXX).
  GDC 다운로드 폴더(이름이 고유번호) 안에 든 파일도 찾는다 (한 단계 아래까지). 링크는 건너뛰고 진짜 파일만,
  같은 환자 파일이 여럿이면 DX1을 먼저, 그다음 이름순으로 하나만 쓴다.

대상 규칙 (2026-11-26, 결과를 보기 전에 정함 · BCNB 대상 조건에 가깝게)
- 여성 (gdc_gender = FEMALE)
- 수술 전 항암 · 방사선 없음 (gdc_history_neoadjuvant_treatment = No)
- 원격 전이 아님 (cbio_PATH_M_STAGE가 M1이 아님)
- 림프절 라벨 (gdc_ajcc_nodes_pathologic_pn)
    N0, N0(i−), N0(i+), N0(mol−), N0(mol+) → 0 (N0). 고립 종양 세포는 병기상 N0
    N1mi 이상 (N1 · N2 · N3 모든 하위 단계) → 1 (N+)
    NX · 기록 없음 → 제외
- 슬라이드가 있는 환자
참고로 남기는 값: 나이, ER · PR · HER2 (IHC), 병리 T 병기, AJCC 판. 종양 크기(cm)는 표에 없어 사진만 모델로 검증한다.
한계: BCNB는 수술 전 영상에서 림프절 음성(cN0)인 환자만이었지만 TCGA는 그 정보가 없다. 슬라이드는 생검이 아닌 수술 검체.

출력: outputs/tcga/cohort.csv (pid, slide, y, pn_raw, age, er, pr, her2, t_stage), 제외 이유별 수 출력
실행: python tcga/make_cohort.py
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR

HOME = Path.home()
SLIDE_DIRS = [HOME / "team_project_final/data/sj/tcga/slides",
              HOME / "team_project_final/data/sj/tcga_other/slides",
              HOME / "tcga4b/hopt/slides"]
PID = re.compile(r"^(TCGA-[A-Z0-9]{2}-[A-Z0-9]{4})")


def find_slides(dirs):
    """환자 ID → 슬라이드 경로 (진짜 파일만, DX1 먼저)"""
    found = {}
    for d in dirs:
        if not d.exists():
            print(f"주의: 폴더 없음 {d}")
            continue
        for f in sorted(list(d.glob("TCGA-*.svs")) + list(d.glob("*/TCGA-*.svs"))):
            if f.is_symlink() or not f.is_file():
                continue
            m = PID.match(f.name)
            if m:
                found.setdefault(m.group(1), []).append(f)
    pick = {}
    for pid, files in found.items():
        files = sorted(files, key=lambda f: ("-DX1." not in f.name, f.name))
        pick[pid] = files[0]
    n_files = sum(len(v) for v in found.values())
    print(f"슬라이드 파일 {n_files}개 (진짜 파일) → 환자 {len(pick)}명, 두 개 이상인 환자 {sum(len(v) > 1 for v in found.values())}명")
    return pick


def pn_label(v):
    s = str(v).upper().replace(" ", "")
    if s.startswith("N0"):
        return 0
    if re.match(r"^N[123]", s):
        return 1
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clinical", default=str(OUT_DIR / "tcga" / "tcga_brca_merged.csv"))
    args = ap.parse_args()
    out = OUT_DIR / "tcga"
    out.mkdir(parents=True, exist_ok=True)

    d = pd.read_csv(args.clinical, low_memory=False)
    d = d.drop_duplicates("patient_id")
    slides = find_slides(SLIDE_DIRS)
    print(f"임상 표 환자 {len(d)}명")

    steps = [("여성", d["gdc_gender"].astype(str).str.upper() == "FEMALE"),
             ("수술 전 치료 없음", d["gdc_history_neoadjuvant_treatment"].astype(str) == "No"),
             ("원격 전이 아님", ~d["cbio_PATH_M_STAGE"].astype(str).str.upper().str.startswith("M1")),
             ("림프절 라벨 있음", d["gdc_ajcc_nodes_pathologic_pn"].map(pn_label).notna()),
             ("슬라이드 있음", d["patient_id"].isin(slides))]
    keep = pd.Series(True, index=d.index)
    for name, cond in steps:
        before = int(keep.sum())
        keep &= cond.fillna(False)
        print(f"  {name:12s}: {before} → {int(keep.sum())}명 (제외 {before - int(keep.sum())})")

    c = d[keep]
    coh = pd.DataFrame({"pid": c["patient_id"], "slide": c["patient_id"].map(lambda p: str(slides[p])),
                        "y": c["gdc_ajcc_nodes_pathologic_pn"].map(pn_label).astype(int),
                        "pn_raw": c["gdc_ajcc_nodes_pathologic_pn"], "age": c["gdc_age_at_diagnosis"],
                        "er": c["gdc_er_status_by_ihc"], "pr": c["gdc_pr_status_by_ihc"], "her2": c["gdc_her2_status_by_ihc"],
                        "t_stage": c["cbio_PATH_T_STAGE"], "ajcc_edition": c["gdc_ajcc_staging_edition"]})
    coh.to_csv(out / "cohort.csv", index=False)
    print(f"\n최종 대상 {len(coh)}명: N0 {int((coh['y'] == 0).sum())} · N+ {int(coh['y'].sum())} ({coh['y'].mean():.0%})")
    print("pN 원래 값:", coh["pn_raw"].value_counts().to_dict())
    print("저장:", out / "cohort.csv")


if __name__ == "__main__":
    main()

"""가상 병원 TCGA 환자 리포트 미리 만들기 (로컬, GPU 없음): 통합 화면(breast-cancer-multimodal-cdss)의 원격 재발 모듈이 읽는 결과.

TCGA 환자는 H&E 모델 학습에 쓴 환자라서, 전체 학습 모델이 아니라 **기관 단위 교차검증 값**을 쓴다
(자기 병원을 학습에서 뺀 모델의 H&E 점수 · 유전자 예측 = data/hsi의 점수 파일 · c2_gene_pred.csv의 TCGA 행).
임상(나이 · 폐경 · pT · 등급 · 림프절 · 아형)은 가상 병원 차트 expected/confirmed_state.json · patient_state.json에서 읽는다.
가상 환자 → TCGA 환자 연결은 mini의 로컬 파일 source_map.csv (vp_id, source_id; git 제외).
대상: 차트 아형이 HR+/HER2−이고 교차검증 값이 있는 환자 (선행항암 · 전이 장면 제외).
실행: python -m module1_recurrence.models.scripts.c2_report_export \\
        --charts ../breast-cancer-multimodal-cdss/modules/prescription/data/virtual_hospital/tcga/charts \\
        --source_map ../team_project_mini/data/virtual_hospital/local/source_map.csv [--ids VH-T0005 VH-T0007]
결과: outputs/module1/report/{vp_id}.json · .png  → 통합 화면의 modules/recurrence/local/outputs/로 복사
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from module1_recurrence.data.scripts.external_fetch import DATA
from module1_recurrence.models.scripts.c2_report import report
from module1_recurrence.models.scripts.c2_report_params import TCGA_CV, load

OUT = DATA.parent / "outputs" / "module1" / "report"


def chart_clinical(folder):
    """가상 병원 차트 → report()의 임상 dict. 기록 없음은 None."""
    items = json.loads((folder / "expected" / "confirmed_state.json").read_text(encoding="utf-8"))["items"]
    state = json.loads((folder / "expected" / "patient_state.json").read_text(encoding="utf-8"))

    def v(key):
        x = (items.get(key) or {}).get("confirmed")
        return None if x in (None, "not_recorded", "not_applicable", "unknown") else x

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    ln = ((state["fields"].get("stage") or {}).get("positive_ln_count") or {}).get("value") or {}
    npos = num(v("stage.positive_ln_count"))
    grade = num(v("grade"))
    return {"id": state["patient_ref"], "age": v("age_at_index"),
            "menopause": {"postmenopausal": "post", "premenopausal": "pre"}.get(v("menopausal_status")),
            "size_mm": num(v("stage.p_size_mm")), "pt": v("stage.pt"), "grade": int(grade) if grade else None,
            "npos": int(npos) if npos is not None else None, "nexam": ln.get("examined") if isinstance(ln, dict) else None,
            "subtype": v("subtype"), "phase": v("setting.phase"), "disease": v("setting.disease")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--charts", type=Path, required=True, help="가상 병원 tcga/charts 폴더")
    ap.add_argument("--source_map", type=Path, required=True, help="mini local/source_map.csv (vp_id, source_id)")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--ids", nargs="*", help="이 환자만 (없으면 전부)")
    args = ap.parse_args()

    p = load()
    genes = [g["gene"] for g in p["genes"]]
    s = pd.read_csv(DATA / "hsi" / p["scores_file"], index_col="id", dtype={"id": str})
    s = s[s.cohort == TCGA_CV]
    gp = pd.read_csv(DATA / "hsi" / "c2_gene_pred.csv", index_col="id", dtype={"id": str})
    gp = gp.loc[gp.cohort == TCGA_CV, genes]
    src = pd.read_csv(args.source_map).set_index("vp_id").source_id
    args.out.mkdir(parents=True, exist_ok=True)

    done, skip = [], {}
    for folder in sorted(d for d in args.charts.iterdir() if (d / "expected" / "confirmed_state.json").is_file()):
        vp = folder.name
        if args.ids and vp not in args.ids:
            continue
        c = chart_clinical(folder)
        tcga = src.get(vp)
        why = ("아형 " + str(c["subtype"]) if str(c["subtype"]).replace("−", "-") != "HR+/HER2-" else
               "선행항암" if c["phase"] == "neoadjuvant" else "전이성" if c["disease"] == "metastatic" else
               "TCGA 연결 없음" if tcga is None else "교차검증 값 없음" if tcga not in s.index or tcga not in gp.index else None)
        if why:
            skip[why] = skip.get(why, 0) + 1
            continue
        report(float(s.score[tcga]), gp.loc[tcga].to_numpy(), c, args.out / vp,
               note="TCGA 기관 단위 교차검증 값 (이 환자의 병원은 학습에서 제외)",
               basis="TCGA 기관 단위 5-fold 교차검증 (자기 병원을 학습에서 뺀 H&E 모델)", p=p)
        done.append(vp)
        print(vp, tcga, flush=True)
    print(f"made {len(done)} -> {args.out} | skipped {skip}")


if __name__ == "__main__":
    main()

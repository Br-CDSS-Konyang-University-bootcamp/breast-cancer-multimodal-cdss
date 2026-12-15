"""결과 JSON 내보내기 — 통합 UI · 리포트로 넘기는 환자별 결과 (착수 문서 4-6 형식을 실제 결과에 맞춘 것)

- 확률: 최종 모델(기본 mil/final.py FINAL_RUN, 2026-12-02부터 all_genbio) 시드 평균 → 검증 세트에서 정한 Platt 보정
- 판정: 보정된 확률 ≥ 임계값(검증 세트에서 민감도 90%로 고정)이면 '전이 의심', 아니면 '저위험'
- 3구간(bin_probs)은 null로 둔다 (2026-11-17 결정). N+ 안에서 1–2개 vs 3개 이상 구분 AUC가 검증 0.505,
  테스트 0.366으로 구분하지 못해, 숫자를 띄우면 개수까지 예측하는 것처럼 오해를 줄 수 있다.
  재현용으로 --with-bins를 주면 outputs/bins/{run}/bins_{split}.csv 값을 넣는다 (mil/bins.py).
- 왼쪽 그림 칸(slide_image): 2026-12-02부터 모든 환자에 조각별 기여 지도(contribution, mil/contribution.py,
  빨강 = 전이 확률을 올린 곳, 파랑 = 내린 곳). 근거 조각(evidence)은 올린 조각 3장 · 내린 조각 3장.
  기여 지도가 없으면 예전 방식: 전이 의심은 히트맵(heatmap) + 주목 조각 3장(topk_uri), 저위험은 썸네일(thumbnail).
- 참고 정보(reference): 종양 추정 비율(0–1)과 그 백분위(BCNB 검증 · 테스트 슬라이드 중), 조직 조각 수, 잉크 비율(0–1).
  '충분 / 부족' 같은 말은 붙이지 않는다 (종양이 적다고 판정이 더 틀리지 않았음, 4-7). 판정을 바꾸지 않는다
- AI가 본 곳의 세포 구성(cell_composition, 전이 의심만, 2026-11-19): mil/cell_composition.py 결과.
  attention 상위 조각(최대 60장)의 핵 종류 비율 + 같은 슬라이드 무작위 조각의 상피 비율(비교용) + 핵 윤곽 그림.
  주목 3장에서 찾은 핵이 MIN_NUCLEI개 미만이면 숫자 대신 '세포 분석 불가'(염색이 옅거나 조직 손상, 테스트 149명 중 5명).
  설명용 · 판정에 쓰지 않음. 종양세포와 정상 상피 구분은 완벽하지 않아 상피 세포(둘의 합)를 주 숫자로 둔다
  저위험 예시(2026-12-15): cell_composition.py --pids로 따로 만든 lowrisk_examples/가 있으면 그 환자(6 · 679)에게도 넣는다.
  그림은 '확률을 가장 많이 내린 3조각'이고 example=True로 표시 (미리 정한 규칙 밖에서 추가한 설명용)
- 수술 후 대조(postop): 실제 pN을 넣을 빈칸. 이 파일에는 정답을 넣지 않는다 (화면에서 수술 뒤 입력)
  (종양 면적으로 저위험을 보류하는 규칙은 테스트에서 효과가 없어 쓰지 않기로 함, 2026-11-16)
- BCNB 대상은 임상 · 영상에서 림프절 음성(원저자 포함 기준)이라 영상 소견은 cN0으로 둔다

출력: outputs/results_json/{split}/{환자번호}.json, all.jsonl
그림 경로(uri)는 outputs/ 기준 상대 경로. 먼저 CUDA_VISIBLE_DEVICES=0 python mil/contribution.py --split {split},
python mil/reliability.py, CUDA_VISIBLE_DEVICES=0 python mil/cell_composition.py (세포 구성), python mil/thumbnails.py (예비)
환자별 결과가 담기므로 GitHub에 올리지 않는다 (outputs/는 커밋 제외).

실행: python mil/export_json.py               # 테스트 세트
      python mil/export_json.py --split val
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, SUMMARY_CSV
from wsi_pipeline.nuclei import SCALE
from mil.final import FINAL_RUN, POWERED_BY, encoder_of, model_version

MIN_NUCLEI = 30   # 주목 3장 핵 합이 이보다 적으면 세포 구성을 보여 주지 않음 (결과 전에 정함)
DISCLAIMER = "연구용 추정치이며 진단 · 처방을 대신하지 않습니다"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=FINAL_RUN)
    ap.add_argument("--split", choices=["val", "test"], default="test")
    ap.add_argument("--with-bins", action="store_true", help="(분석용) 3구간 확률을 넣음. 화면용 기본은 null")
    args = ap.parse_args()

    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    pr = pd.read_csv(OUT_DIR / "mil" / args.run / f"{args.split}_pred.csv", dtype={"pid": str})
    p = np.clip(pr["p_mean"].to_numpy(), 1e-6, 1 - 1e-6)
    pr["p_cal"] = 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))

    est_f = OUT_DIR / "reliability" / args.run / "tumor_estimate.csv"
    est = pd.read_csv(est_f, dtype={"pid": str}).set_index("pid") if est_f.exists() else None
    qual = pd.read_csv(SUMMARY_CSV, dtype={"pid": str}).set_index("pid")
    heat_dir = OUT_DIR / "heatmap" / args.run
    thumb_dir = OUT_DIR / "thumbnail"
    contrib_dir = OUT_DIR / "contribution" / args.run / args.split
    contrib_rel = f"contribution/{args.run}/{args.split}"
    rank = est["tumor_est"].rank(pct=True) if est is not None else None   # 검증 · 테스트 슬라이드 중 백분위
    bins_f = OUT_DIR / "bins" / args.run / f"bins_{args.split}.csv"
    bins = pd.read_csv(bins_f, dtype={"pid": str}).set_index("pid") if (args.with_bins and bins_f.exists()) else None

    out = OUT_DIR / "results_json" / args.split
    out.mkdir(parents=True, exist_ok=True)
    cells_dir = OUT_DIR / "cells" / f"{args.run}_x{SCALE:g}"   # 세포 구성은 wsi_pipeline.nuclei.SCALE 배율 결과
    def load_cells(d):
        if not (d / "patient_cells.csv").exists():
            return None
        pc = pd.read_csv(d / "patient_cells.csv", dtype={"pid": str})
        top3 = pd.read_csv(d / "patch_cells.csv", dtype={"pid": str})
        top3 = top3[(top3["group"] == "top") & (top3["attention_rank"] < 3)].groupby("pid")["n_nuclei"].sum()
        return (pc[pc["group"] == "top"].set_index("pid"), pc[pc["group"] == "random"].set_index("pid"), top3)

    cells = load_cells(cells_dir)
    low_dir = cells_dir / "lowrisk_examples"                    # 저위험 예시 (cell_composition.py --pids)
    low_cells = load_cells(low_dir)

    def cell_block(pid, high):
        src, d = (cells, cells_dir) if high else (low_cells, low_dir)
        if src is None or pid not in src[0].index:
            return None
        top, rnd, n3 = src
        if n3.get(pid, 0) < MIN_NUCLEI:
            return {"available": False, "reason": "세포 분석 불가 (염색이 옅거나 조직 손상으로 핵을 거의 찾지 못함)"}
        c = top.loc[pid]
        if high:
            img = d / f"raised_cells_{pid}.png"                      # 화면 ② 근거 조각(확률을 올린 3장)과 같은 조각
            if not img.exists():
                img = d / f"topk_cells_{pid}.png"                    # 예전: attention 상위 3장
            img_note = ("확률을 가장 많이 올린 조각 3장의 핵 윤곽" if img.name.startswith("raised")
                        else "AI가 많이 본 조각 3장의 핵 윤곽")
        else:
            img = d / f"lowered_cells_{pid}.png"                     # 저위험: 화면 ② 파란 근거 조각(확률을 내린 3장)
            img_note = "확률을 가장 많이 내린 조각 3장의 핵 윤곽"
        block = {"available": True, "n_patches": int(c["n_patches"]), "n_nuclei": int(c["n_nuclei"]),
                "epithelial": round(float(c["frac_epithelial"]), 3),
                "neoplastic": round(float(c["frac_neoplastic"]), 3),
                "inflammatory": round(float(c["frac_inflammatory"]), 3),
                "connective": round(float(c["frac_connective"]), 3),
                "random_epithelial": round(float(rnd.loc[pid, "frac_epithelial"]), 3) if pid in rnd.index else None,
                "image_uri": img.relative_to(OUT_DIR).as_posix() if img.exists() else None,
                "image_note": img_note,
                "note": "AI가 많이 본 조각(attention 상위)의 세포 구성 (설명용 · 판정에 쓰지 않음). 상피 = 종양세포 + 정상 상피, "
                        "둘의 구분은 완벽하지 않음. random_epithelial은 같은 슬라이드 무작위 조각의 상피 비율"}
        if not high:
            block["example"] = True
            block["example_note"] = "저위험 예시로 추가한 설명용 (전이 의심 환자에게만 보여 주는 원래 규칙 밖)"
        return block

    lines, missing_img = [], []
    for _, r in pr.iterrows():
        pid, pc = r["pid"], float(r["p_cal"])
        high = pc >= prm["threshold"]
        heat, topk, thumb = heat_dir / f"heatmap_{pid}.png", heat_dir / f"topk_{pid}.png", thumb_dir / f"{pid}.png"
        cmap = contrib_dir / f"contrib_{pid}.png"
        up, down = contrib_dir / f"raised_{pid}.png", contrib_dir / f"lowered_{pid}.png"
        if cmap.exists():
            image = {"type": "contribution", "uri": f"{contrib_rel}/{cmap.name}",
                     "note": "빨강 = 전이 확률을 올린 곳, 파랑 = 내린 곳 (설명용 · 진단 근거 아님). "
                             "색 진하기는 이 슬라이드 안에서만 비교"}
        elif high and heat.exists():
            image = {"type": "heatmap", "uri": f"heatmap/{args.run}/{heat.name}",
                     "note": "AI가 많이 본 부위 (설명용, 진단 근거 아님)"}
        elif thumb.exists():
            image = {"type": "thumbnail", "uri": f"thumbnail/{thumb.name}", "note": "판정에 쓴 슬라이드 (색 표시 없음)"}
        else:
            image = None
            missing_img.append(pid)
        has_est = est is not None and pid in est.index
        rec = {
            "module": "2",
            "module_name": "수술 전 림프절 전이 예측",
            "stage": "S2",
            "patient_id": f"BCNB-{pid}",
            "p_node_positive": round(pc, 3),
            "risk_label": "전이 의심" if high else "저위험",
            "threshold": round(float(prm["threshold"]), 3),
            "threshold_rule": f"검증 세트에서 민감도 {prm['target_sens']:.0%} 이상이 되도록 고정",
            "bin_probs": ({"N0": round(float(bins.loc[pid, "p_n0"]), 3), "N+(1-2)": round(float(bins.loc[pid, "p_n1_2"]), 3),
                           "N+(>=3)": round(float(bins.loc[pid, "p_n3plus"]), 3)}
                          if bins is not None and pid in bins.index else None),
            "bin_note": ("분석용 참고 확률 · 판정에 쓰지 않음" if bins is not None else
                         "전이 개수(1–2개 vs 3개 이상)는 구분하지 못해 제공하지 않음"),
            "imaging_cN": "cN0",
            "alert": "영상 N0이지만 전이 의심: 겨드랑이 초음파 재확인 권고 · 수술 범위 계획 참고" if high else None,
            "slide_image": image,
            "evidence": ({"raised_uri": f"{contrib_rel}/{up.name}" if up.exists() else None,
                          "lowered_uri": f"{contrib_rel}/{down.name}" if down.exists() else None,
                          "note": "전이 확률을 가장 많이 올린 조각 3장(빨강 테두리) · 내린 조각 3장(파랑 테두리), 설명용"}
                         if cmap.exists() else None),
            "topk_uri": f"heatmap/{args.run}/{topk.name}" if (high and topk.exists() and not cmap.exists()) else None,
            "topk_note": "AI가 많이 본 조각 (설명용)" if (high and topk.exists() and not cmap.exists()) else None,
            "cell_composition": cell_block(pid, high),
            "reference": {
                "tumor_frac_est": round(float(est.loc[pid, "tumor_est"]), 3) if has_est else None,
                "tumor_frac_rank": round(float(rank.loc[pid]), 2) if has_est else None,
                "n_patches": int(qual.loc[pid, "n_0.5"]) if pid in qual.index else None,
                "ink_frac": round(float(qual.loc[pid, "ink_pct"]) / 100, 3) if pid in qual.index else None,
                "note": "참고 정보 · 판정에 쓰지 않음 (종양 추정은 사진 특징으로 낸 추정치)",
            },
            "postop": {"pN": None, "agree": None, "note": "수술 후 실제 pN을 입력하면 예측과 자동 대조"},
            "neoadjuvant": False,
            "disclaimer": DISCLAIMER,
            "model_version": model_version(args.run),
            "powered_by": POWERED_BY.get(encoder_of(args.run)),
            "generated_at": date.today().isoformat(),
        }
        (out / f"{pid}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        lines.append(json.dumps(rec, ensure_ascii=False))
    (out / "all.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    n_high = int((pr["p_cal"] >= prm["threshold"]).sum())
    print(f"{args.split}: {len(pr)}명 → 전이 의심 {n_high}명 · 저위험 {len(pr) - n_high}명 | 저장 위치: {out}")
    kinds = pd.Series([json.loads(x)["slide_image"]["type"] if json.loads(x)["slide_image"] else "없음" for x in lines]).value_counts()
    print("왼쪽 그림 칸:", ", ".join(f"{k} {v}명" for k, v in kinds.items()))
    n_no_map = sum(1 for x in lines if (json.loads(x)["slide_image"] or {}).get("type") != "contribution")
    if n_no_map:
        print(f"주의: {n_no_map}명은 기여 지도가 없어 예전 그림으로 대신함 → CUDA_VISIBLE_DEVICES=0 python mil/contribution.py --split {args.split}")
    if not (OUT_DIR / "reliability" / args.run / "tumor_estimate.csv").exists():
        print(f"주의: 참고 정보(종양 추정)가 비어 있음 → python mil/reliability.py --run {args.run}")
    if cells is None:
        print(f"주의: 세포 구성이 비어 있음 → CUDA_VISIBLE_DEVICES=0 python mil/cell_composition.py --run {args.run}")
    if missing_img:
        print(f"주의: 그림이 없는 환자 {len(missing_img)}명 → python mil/thumbnails.py --split {args.split}")
    print("예시:\n" + json.dumps(json.loads(lines[0]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

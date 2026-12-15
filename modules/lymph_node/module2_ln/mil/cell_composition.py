"""AI가 본 곳의 세포 구성 (2단계 '의심 부위 세포 분석', 2026-11-19)

1단계: 최종 MIL(mil/final.py FINAL_RUN)의 attention으로 '전이 의심' 환자의 많이 본 조각을 고른다 (히트맵과 같음).
2단계: 그 조각에만 핵 분할(HoVer-Net PanNuke, BCNB 조각을 ×1.5로 키움 = TCGA 기준 핵 크기, --scale로 바꿀 수 있음, wsi_pipeline/nuclei.py)을 돌려 세포 구성을 센다.

규칙 (결과를 보기 전에 정함)
- 대상: 테스트 세트에서 검증 세트로 정한 임계값을 넘은 '전이 의심' 환자 전원
- 조각 묶음 (환자마다)
  · top    : attention 상위 10% (최소 5장), 많으면 MAX_K장까지 (attention 높은 순)
  · random : top이 아닌 조각에서 같은 수를 무작위 (비교용, 시드 고정)
- 지표 (묶음마다, 핵 수로 나눈 비율)
  · 주 지표: 상피 세포 비율 = 종양세포 + 정상 상피 (둘의 구분이 흔들려 합침)
  · 보조: 종양세포 비율, 염증세포 비율, 결합조직 비율, 상피 핵 넓이 중앙값(μm²), 상피 핵 둥근 정도 중앙값
- 비교: 환자마다 (top − random)을 구해 중앙값과 부호 순위 검정(Wilcoxon) p값. 히트맵 질문 '상위 조각의 67%는
  종양 표시 밖'에 답하기 위해, top 조각 중 종양 표시 밖 조각의 상피 비율도 따로 본다.
- 판정(전이 의심 / 저위험)에는 쓰지 않고 새 임계값도 만들지 않는다. 설명용 · 참고 정보.
한계: 종양세포와 정상 상피 구분은 완벽하지 않다. 배율은 학습 세트 슬라이드 5장으로 정한 추정값이다.

출력: outputs/cells/{run}_x{배율}/  (11-19의 ×2.5 결과는 폴더 이름을 {run}_x2.5로 바꿔 비교용으로 둠)
- patch_cells.csv   : 조각마다 묶음 · 종양 표시 안 여부 · 종류별 핵 수 · 상피 핵 넓이 · 둥근 정도
- patient_cells.csv : 환자 · 묶음마다 지표
- topk_cells_{pid}.png : attention 상위 3조각의 핵 윤곽 (화면 '주목 조각'용, 빨강 종양 · 주황 정상 상피 · 초록 염증 · 파랑 결합조직)
BCNB 원본이 들어가므로 GitHub에 올리지 않는다.

저위험 예시 (--pids, 2026-12-15): 시연용으로 지정한 테스트 저위험 환자 몇 명(6 · 679)에게만 세포 구성을 추가한다.
- 위 규칙(대상: 전이 의심 전원) 밖에서 나중에 추가한 설명용이다. 통계(118명 비교)에는 넣지 않도록 결과를 따로 둔다:
  outputs/cells/{run}_x{배율}/lowrisk_examples/ (patch_cells.csv · patient_cells.csv · lowered_cells_{pid}.png)
- 숫자는 같은 규칙(attention 상위 vs 같은 슬라이드 무작위), 핵 윤곽 그림은 화면 ② 파란 근거 조각과 같은
  '확률을 가장 많이 내린 3조각'에 그린다. 판정에는 쓰지 않는다.

실행 (서버, module2_cell 환경, GPU 1번, tmux 권장 · 1–2시간)
  CUDA_VISIBLE_DEVICES=1 python mil/cell_composition.py --limit 3     # 먼저 3명만 시험
  CUDA_VISIBLE_DEVICES=1 python mil/cell_composition.py               # 전원 (이미 끝난 환자는 건너뜀)
  CUDA_VISIBLE_DEVICES=1 python mil/cell_composition.py --redraw      # 분석은 그대로, 화면용 그림(topk_cells)만 다시 그림
  CUDA_VISIBLE_DEVICES=0 python mil/cell_composition.py --raised      # 화면용: 확률을 가장 많이 올린 3조각에 핵 윤곽 (raised_cells)
  CUDA_VISIBLE_DEVICES=0 python mil/cell_composition.py --pids 6 679  # 저위험 예시 (아래), 몇 분

화면 그림 기준 (2026-12-03): 결과 화면 ② 근거 조각은 '확률을 가장 많이 올린 3조각'(mil/contribution.py)이라, 핵 윤곽 그림도
같은 3조각에 그린다 (--raised → raised_cells_{pid}.png, export_json이 우선 사용). 세포 구성 숫자는 위 규칙(attention 상위)
그대로 둔다: 테스트 전이 의심 118명에서 attention 상위와 '올린' 상위 조각 겹침 중앙값 77%, 올린 3조각이 attention 상위 안에
드는 비율 중앙값 100%, attention 상위 중 확률을 내린 조각 2%라 숫자는 거의 같다고 봄.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, WSI_DIR, COORDS_DIR
from wsi_pipeline.nuclei import SCALE, TYPES, load_model, segment, overlay, nucleus_table
from mil.final import FINAL_RUN

Image.MAX_IMAGE_PIXELS = None
TOP_FRAC, TOP_MIN, MAX_K, N_FIG, FIG = 0.10, 5, 60, 3, 512
EPI = (1, 5)


def clean(patch_f):
    """같은 환자가 두 번 처리돼 줄이 겹치면 정리 (2026-11-26, 두 창에서 동시에 돌린 일이 있었음)
    - top: 같은 조각(pid, x, y)은 한 번만
    - random: 환자마다 먼저 기록된 것부터 top과 같은 수만 (처음 실행의 무작위 조각)
    정리한 줄이 있으면 원래 파일을 patch_cells_raw.csv로 남기고 patch_cells.csv를 바꾼다."""
    raw = pd.read_csv(patch_f, dtype={"pid": str})
    top = raw[raw["group"] == "top"].drop_duplicates(["pid", "x", "y"])
    k = top.groupby("pid").size()
    rnd = raw[raw["group"] == "random"].drop_duplicates(["pid", "x", "y"])
    rnd = rnd[rnd.groupby("pid").cumcount() < rnd["pid"].map(k).fillna(0)]
    pc = pd.concat([top, rnd]).sort_index()
    if len(pc) < len(raw):
        backup = patch_f.with_name("patch_cells_raw.csv")
        if not backup.exists():
            raw.to_csv(backup, index=False)
        pc.to_csv(patch_f, index=False)
        print(f"겹친 줄 정리: {len(raw)} → {len(pc)}줄 (원래 파일: {backup.name})")
    return pc


def save_sheet(panels, path):
    sheet = Image.new("RGB", (FIG * len(panels), FIG), "white")
    for j, pnl in enumerate(panels):
        sheet.paste(pnl.resize((FIG, FIG)), (FIG * j, 0))
    sheet.save(path)


def redraw(args, pids, device, out):
    """attention 상위 N_FIG 조각만 다시 분할해 큰 그림으로 저장 (분석 결과 파일은 건드리지 않음)"""
    from mil.heatmap import attention_maps
    maps = attention_maps(args.run, pids, args.seeds)
    model = load_model(device)
    for n, pid in enumerate(pids, 1):
        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        top = np.argsort(maps[pid][1])[::-1][:N_FIG]
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
        panels = []
        for i in top:
            tile, inst, tp = segment(model, img, int(coords[i][0]), int(coords[i][1]), args.scale, device)
            panels.append(overlay(tile, nucleus_table(inst, tp)[1]))
        del img
        save_sheet(panels, out / f"topk_cells_{pid}.png")
        if n % 20 == 0:
            print(f"  그림 {n}/{len(pids)}")
    print(f"그림 {len(pids)}명 다시 저장 ({FIG}px × {N_FIG}장) | 저장 위치: {out}")


def redraw_raised(args, pids, device, out, lowered=False):
    """확률을 가장 많이 올린(lowered=True면 내린) N_FIG 조각(기여 지도와 같은 조각)에 핵 윤곽을 그림 (분석 결과 파일은 건드리지 않음)"""
    vdir = OUT_DIR / "contribution" / args.run / "test" / "values"
    model = load_model(device)
    done = 0
    for n, pid in enumerate(pids, 1):
        vf = vdir / f"{pid}.csv"
        if not vf.exists():
            print(f"  {pid}: 기여 값 없음 → 먼저 python mil/contribution.py")
            continue
        v = pd.read_csv(vf)
        up = (v[v["contribution"] < 0].nsmallest(N_FIG, "contribution") if lowered
              else v[v["contribution"] > 0].nlargest(N_FIG, "contribution"))
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
        panels = []
        for x, y in up[["x", "y"]].to_numpy(dtype=int):
            tile, inst, tp = segment(model, img, int(x), int(y), args.scale, device)
            panels.append(overlay(tile, nucleus_table(inst, tp)[1]))
        del img
        if panels:
            save_sheet(panels, out / f"{'lowered' if lowered else 'raised'}_cells_{pid}.png")
            done += 1
        if n % 20 == 0:
            print(f"  그림 {n}/{len(pids)}")
    print(f"확률을 {'내린' if lowered else '올린'} 조각 핵 윤곽 그림 {done}명 ({FIG}px × 최대 {N_FIG}장) | 저장 위치: {out}")


def main():
    import torch
    from mil.heatmap import attention_maps
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=FINAL_RUN)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--scale", type=float, default=SCALE, help="BCNB 조각을 키우는 배율 (기본 wsi_pipeline.nuclei.SCALE)")
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 이 수의 환자만 (시험용)")
    ap.add_argument("--redraw", action="store_true", help="분석은 그대로 두고 주목 조각 그림만 다시 그림")
    ap.add_argument("--raised", action="store_true", help="분석은 그대로, 확률을 가장 많이 올린 3조각에 핵 윤곽 그림 (화면용)")
    ap.add_argument("--pids", nargs="+", default=None,
                    help="저위험 예시: 이 BCNB 번호만 (판정과 관계없이) 분석해 lowrisk_examples/에 따로 저장")
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rng = np.random.default_rng(0)
    out = OUT_DIR / "cells" / f"{args.run}_x{args.scale:g}"     # 배율마다 따로 저장
    out.mkdir(parents=True, exist_ok=True)

    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    te = pd.read_csv(OUT_DIR / "mil" / args.run / "test_pred.csv", dtype={"pid": str})
    p = np.clip(te["p_mean"].to_numpy(), 1e-6, 1 - 1e-6)
    te["p_cal"] = 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))
    flagged = te[te["p_cal"] >= prm["threshold"]].sort_values("p_cal", ascending=False)
    if args.pids:
        want = [str(x).removeprefix("BCNB-").lstrip("0") or "0" for x in args.pids]
        missing = [x for x in want if x not in set(te["pid"])]
        if missing:
            sys.exit(f"테스트 세트에 없는 번호: {missing}")
        flagged = te[te["pid"].isin(want)]
        for _, r in flagged.iterrows():
            print(f"  {r['pid']}: 전이 확률 {r['p_cal']:.1%} ({'전이 의심' if r['p_cal'] >= prm['threshold'] else '저위험'})")
        out = out / "lowrisk_examples"                          # 118명 통계 파일과 섞지 않음
        out.mkdir(parents=True, exist_ok=True)
    if args.limit:
        flagged = flagged.head(args.limit)
    print(f"장치: {device} | 전이 의심 {len(flagged)}명 | 배율 ×{args.scale} | 조각 묶음 top · random 각 최대 {MAX_K}장")

    patch_f = out / "patch_cells.csv"
    done = set(pd.read_csv(patch_f, dtype={"pid": str})["pid"]) if patch_f.exists() else set()
    todo = [pid for pid in flagged["pid"] if pid not in done]
    if args.redraw:
        redraw(args, flagged["pid"].tolist(), device, out)
        return
    if args.raised:
        redraw_raised(args, flagged["pid"].tolist(), device, out)
        return
    maps = attention_maps(args.run, todo, args.seeds) if todo else {}
    model = load_model(device) if todo else None
    ann_dir = OUT_DIR / "annotated_v2"

    for n, pid in enumerate(todo, 1):
        t0 = time.time()
        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        att = maps[pid][1]
        assert len(att) == len(coords), f"{pid}: attention {len(att)}개와 좌표 {len(coords)}개 수가 다름"
        f = ann_dir / f"{pid}.csv"
        in_tumor = pd.read_csv(f)["in_tumor"].to_numpy().astype(bool) if f.exists() else np.zeros(len(att), bool)
        order = np.argsort(att)[::-1]
        k = min(MAX_K, max(TOP_MIN, int(round(TOP_FRAC * len(att)))))
        top = order[:k]
        rest = order[k:]
        rand = rng.choice(rest, min(k, len(rest)), replace=False) if len(rest) else np.array([], int)
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
        rows, panels = [], []
        for group, idx in [("top", top), ("random", rand)]:
            for rank, i in enumerate(idx):
                x, y = map(int, coords[i])
                tile, inst, tp = segment(model, img, x, y, args.scale, device)
                nuc, info = nucleus_table(inst, tp)
                row = {"pid": pid, "group": group, "x": x, "y": y, "attention_rank": int(np.where(order == i)[0][0]),
                       "in_tumor": bool(in_tumor[i]), "n_nuclei": len(nuc)}
                for t, name in TYPES.items():
                    row[f"n_{name}"] = sum(r["type"] == t for r in nuc)
                epi = [r for r in nuc if r["type"] in EPI]
                row["epi_area_um2"] = round(float(np.median([r["area_um2"] for r in epi])), 2) if epi else np.nan
                row["epi_circularity"] = round(float(np.nanmedian([r["circularity"] for r in epi])), 3) if epi else np.nan
                rows.append(row)
                if group == "top" and rank < N_FIG:
                    panels.append(overlay(tile, info).resize((FIG, FIG)))
        del img
        if panels:
            sheet = Image.new("RGB", (FIG * len(panels), FIG), "white")
            for j, pnl in enumerate(panels):
                sheet.paste(pnl, (FIG * j, 0))
            sheet.save(out / f"topk_cells_{pid}.png")
        pd.DataFrame(rows).to_csv(patch_f, mode="a", header=not patch_f.exists(), index=False)   # 환자마다 저장 (중간에 멈춰도 이어서)
        print(f"  {n}/{len(todo)} {pid}: 조각 {len(rows)}장, {time.time() - t0:.0f}초")

    # ---- 환자 · 묶음별 지표와 비교 ----
    pc = clean(patch_f)
    pc = pc[pc["pid"].isin(flagged["pid"])]
    cnt = [f"n_{name}" for name in TYPES.values()]
    agg = []
    for (pid, g), d in pc.groupby(["pid", "group"]):
        tot = d[cnt].sum()
        n = tot.sum()
        agg.append({"pid": pid, "group": g, "n_patches": len(d), "n_nuclei": int(n),
                    "frac_epithelial": (tot["n_Neoplastic"] + tot["n_Epithelial"]) / n if n else np.nan,
                    "frac_neoplastic": tot["n_Neoplastic"] / n if n else np.nan,
                    "frac_inflammatory": tot["n_Inflammatory"] / n if n else np.nan,
                    "frac_connective": tot["n_Connective"] / n if n else np.nan,
                    "epi_area_um2": d["epi_area_um2"].median(), "epi_circularity": d["epi_circularity"].median(),
                    "frac_in_tumor_annot": d["in_tumor"].mean()})
    pt = pd.DataFrame(agg).round(4)
    pt.to_csv(out / "patient_cells.csv", index=False)
    if args.pids:
        redraw_raised(args, flagged["pid"].tolist(), device, out, lowered=True)
        for pid, d in pt.groupby("pid"):
            g = d.set_index("group")
            print(f"  {pid}: 상피 AI가 본 곳 {g.loc['top', 'frac_epithelial']:.0%} vs 무작위 "
                  f"{g.loc['random', 'frac_epithelial']:.0%} · 종양세포 {g.loc['top', 'frac_neoplastic']:.0%}")
        print("저위험 예시 (설명용 · 규칙 밖 추가) | 저장 위치:", out)
        return
    from scipy.stats import wilcoxon

    w = pt.pivot(index="pid", columns="group")
    print(f"\n===== AI가 많이 본 조각(top) vs 같은 슬라이드 무작위 조각(random), 환자 {len(w)}명 =====")
    for m, lab in [("frac_epithelial", "상피 세포 비율 (주 지표)"), ("frac_neoplastic", "종양세포 비율"),
                   ("frac_inflammatory", "염증세포 비율"), ("frac_connective", "결합조직 비율"),
                   ("epi_area_um2", "상피 핵 넓이 μm²"), ("epi_circularity", "상피 핵 둥근 정도"),
                   ("frac_in_tumor_annot", "(참고) 의사 종양 표시 안 조각 비율")]:
        a, b = w[(m, "top")], w[(m, "random")]
        ok = a.notna() & b.notna()
        d = (a - b)[ok]
        pval = wilcoxon(d).pvalue if len(d) > 5 and (d != 0).any() else np.nan
        print(f"{lab:28s} top {a[ok].median():.3f} vs random {b[ok].median():.3f} | 차이 중앙값 {d.median():+.3f} "
              f"| top이 더 큰 환자 {(d > 0).mean():.0%} | p={pval:.2g}")
    tp_ = pc[pc["group"] == "top"]
    outside = tp_[~tp_["in_tumor"]]
    s_out = outside[cnt].sum()
    n_out = s_out.sum()
    if n_out:
        print(f"\n[히트맵 질문] top 조각 중 종양 표시 밖 {len(outside)}장 ({len(outside) / len(tp_):.0%}): "
              f"상피 세포 비율 {(s_out['n_Neoplastic'] + s_out['n_Epithelial']) / n_out:.2f}, "
              f"종양세포 {s_out['n_Neoplastic'] / n_out:.2f}, 결합조직 {s_out['n_Connective'] / n_out:.2f}")
    print("주의: 설명용 · 판정에 쓰지 않음. 종양세포와 정상 상피 구분은 완벽하지 않음 | 저장 위치:", out)


if __name__ == "__main__":
    main()

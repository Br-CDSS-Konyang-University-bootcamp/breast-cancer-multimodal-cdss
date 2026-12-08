"""히트맵 (고위험 보조): '전이 의심' 환자에서 AI가 많이 본 부위 · 조각 + 종양 표시와의 겹침

- 모델: 최종 모델(기본 mil/final.py FINAL_RUN)의 시드별 attention을 평균
- 결과 화면의 그림 칸은 방향이 있는 조각별 기여 지도(mil/contribution.py)로 바뀌었다 (2026-12-02). 이 파일은 비교 · 분석용
- 대상: 테스트 세트에서 검증 세트로 정한 임계값(outputs/calibration/{run}/params.json)을 넘은 '전이 의심' 환자
- attention은 '점수에 크게 쓰인 조각'이지 원인이 아니다 → 화면 문구는 "AI가 많이 본 부위 (설명용)"

출력: outputs/heatmap/{run}/
- heatmap_{pid}.png : 슬라이드 썸네일 위 attention 색 (노랑 → 빨강, 상위 조각일수록 진함) + 종양 표시 테두리(초록)
- topk_{pid}.png    : attention 상위 조각 확대 (기본 3조각, --topk. 주황 테두리 = 종양 표시 안)
- overlap.csv       : 환자별 상위 조각 중 종양 표시 안 비율 vs 전체 조각 중 종양 표시 안 비율(기준) → 배수
그림에는 BCNB 원본 조각이 들어가므로 GitHub에 올리지 않는다 (outputs/는 커밋 제외).

실행 (서버, GPU 1번)
  CUDA_VISIBLE_DEVICES=1 python mil/heatmap.py              # 그림 5명 + 겹침은 '전이 의심' 전원
  CUDA_VISIBLE_DEVICES=1 python mil/heatmap.py --n-figs 10
  CUDA_VISIBLE_DEVICES=1 python mil/heatmap.py --all-figs        # 결과 화면용: '전이 의심' 전원 그림 (export_json.py가 씀)
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, WSI_DIR, COORDS_DIR
from wsi_pipeline.tissue import load_small, DOWN
from wsi_pipeline.select_annotated import load_polygons
from mil.final import FINAL_RUN, encoder_of, clinical_of

Image.MAX_IMAGE_PIXELS = None
PATCH = 256
TOP_FRAC = 0.10       # 상위 10% 조각을 '많이 본 조각'으로 봄
TOP_MIN = 5


def attention_maps(run, pids, seeds):
    """환자별 (전이 확률 평균, attention 평균) — 시드마다 softmax한 attention을 평균"""
    import torch
    from baselines.baseline_clinical import load_table, prepare, load_split
    from mil.train_mil import load_bags, clinical_matrix, make_model
    device = "cuda" if torch.cuda.is_available() else "cpu"
    clin_name = clinical_of(run)
    d = prepare(load_table())
    d["split"] = d["pid"].map(load_split())
    clin, clin_dim = clinical_matrix(d, clin_name) if clin_name else (None, 0)
    bags = load_bags(pids, encoder_of(run), "all")
    out = {}
    models = []
    for s in seeds:
        m = make_model(bags, clin_dim, device)
        m.load_state_dict(torch.load(OUT_DIR / "mil" / run / f"seed{s}.pt", map_location=device))
        m.eval()
        models.append(m)
    with torch.no_grad():
        for pid in pids:
            x = torch.from_numpy(bags[pid]).float().to(device)
            c = torch.from_numpy(clin[pid]).to(device) if clin is not None else None
            ps, atts = [], []
            for m in models:
                logit, a, _ = m(x, c)
                ps.append(torch.sigmoid(logit).item())
                atts.append(a.cpu().numpy())
            out[pid] = (float(np.mean(ps)), np.mean(atts, axis=0))
    return out


def colour(r):
    """0–1 순위 → 노랑(255,220,0) ~ 빨강(220,0,0)"""
    return (int(255 - 35 * r), int(220 * (1 - r)), 0)


def draw_heatmap(pid, coords, att, in_tumor, path):
    small, W, H = load_small(WSI_DIR / f"{pid}.jpg")
    base = Image.fromarray(small).convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rank = att.argsort().argsort() / max(len(att) - 1, 1)         # 0(가장 낮음) ~ 1(가장 높음)
    p = PATCH // DOWN
    for (x, y), r in zip(coords, rank):
        if r >= 0.5:                                               # 위쪽 절반만 칠해 배경 조직은 보이게
            alpha = int(60 + 160 * (r - 0.5) / 0.5)
            d.rectangle([x // DOWN, y // DOWN, x // DOWN + p, y // DOWN + p], fill=colour(r) + (alpha,))
    img = Image.alpha_composite(base, layer).convert("RGB")
    dd = ImageDraw.Draw(img)
    for poly in load_polygons(pid):
        pts = [(float(a) / DOWN, float(b) / DOWN) for a, b in poly]
        dd.line(pts + [pts[0]], fill=(0, 170, 0), width=2)
    img.save(path)


def draw_topk(pid, coords, att, in_tumor, path, k=3):
    img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
    top = np.argsort(att)[::-1][:k]
    sheet = Image.new("RGB", (256 * len(top), 256), "white")
    for j, i in enumerate(top):
        x, y = coords[i]
        tile = img.crop((x, y, x + PATCH, y + PATCH))
        if in_tumor is not None and in_tumor[i]:
            ImageDraw.Draw(tile).rectangle([0, 0, PATCH - 1, PATCH - 1], outline=(255, 140, 0), width=6)
        sheet.paste(tile, (256 * j, 0))
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=FINAL_RUN)
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--n-figs", type=int, default=5, help="그림을 그릴 환자 수 (확률이 높은 순)")
    ap.add_argument("--all-figs", action="store_true", help="'전이 의심' 전원 그림 (결과 화면용)")
    ap.add_argument("--topk", type=int, default=3, help="주목 조각 확대 수 (결과 화면은 3장)")
    args = ap.parse_args()

    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    te = pd.read_csv(OUT_DIR / "mil" / args.run / "test_pred.csv", dtype={"pid": str})
    p = np.clip(te["p_mean"].to_numpy(), 1e-6, 1 - 1e-6)
    te["p_cal"] = 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))
    flagged = te[te["p_cal"] >= prm["threshold"]].sort_values("p_cal", ascending=False)
    print(f"테스트 {len(te)}명 중 '전이 의심' {len(flagged)}명 (임계값 {prm['threshold']:.3f}, 그중 실제 N+ {int(flagged['y'].sum())}명)")

    if args.all_figs:
        args.n_figs = len(flagged)
    maps = attention_maps(args.run, flagged["pid"].tolist(), args.seeds)
    out = OUT_DIR / "heatmap" / args.run
    out.mkdir(parents=True, exist_ok=True)
    ann = pd.read_csv(OUT_DIR / "annotated_v2" / "summary.csv", dtype={"pid": str}).set_index("pid")

    rows = []
    for n, (_, r) in enumerate(flagged.iterrows()):
        pid = r["pid"]
        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        att = maps[pid][1]
        assert len(att) == len(coords), f"{pid}: attention {len(att)}개와 좌표 {len(coords)}개 수가 다름"
        ok = pid in ann.index and ann.loc[pid, "status"] == "ok" and ann.loc[pid, "n_tumor"] > 0
        in_tumor = pd.read_csv(OUT_DIR / "annotated_v2" / f"{pid}.csv")["in_tumor"].to_numpy().astype(bool) if ok else None
        k = max(TOP_MIN, int(round(TOP_FRAC * len(att))))
        top = np.argsort(att)[::-1][:k]
        row = {"pid": pid, "y": int(r["y"]), "p_cal": round(float(r["p_cal"]), 3), "n_patches": len(att), "k": k}
        if in_tumor is not None:
            row.update(top_in_tumor=round(float(in_tumor[top].mean()), 3), base_in_tumor=round(float(in_tumor.mean()), 3))
            row["ratio"] = round(row["top_in_tumor"] / row["base_in_tumor"], 2) if row["base_in_tumor"] > 0 else None
        rows.append(row)
        if n < args.n_figs:
            draw_heatmap(pid, coords, att, in_tumor, out / f"heatmap_{pid}.png")
            draw_topk(pid, coords, att, in_tumor, out / f"topk_{pid}.png", k=args.topk)
            print(f"  그림 {n + 1}/{args.n_figs}: {pid} (실제 {'N+' if r['y'] else 'N0'}, 확률 {r['p_cal']:.0%})")

    s = pd.DataFrame(rows)
    s.to_csv(out / "overlap.csv", index=False)
    v = s.dropna(subset=["top_in_tumor"]) if "top_in_tumor" in s else s.iloc[0:0]
    print("\n===== 상위 attention 조각과 종양 표시의 겹침 ('전이 의심' 환자) =====")
    if len(v):
        print(f"환자 {len(v)}명 | 상위 {TOP_FRAC:.0%} 조각 중 종양 표시 안: 중앙값 {v['top_in_tumor'].median():.1%} "
              f"vs 전체 조각 기준 {v['base_in_tumor'].median():.1%} | 배수 중앙값 {v['ratio'].median():.1f}배 | "
              f"기준보다 높은 환자 {(v['ratio'] > 1).mean():.0%}")
    print("주의: 종양 표시는 종양 일부에만 그려져 있어, 표시 밖 조각도 실제로는 종양일 수 있음 (겹침은 하한값)")
    print("저장 위치:", out)


if __name__ == "__main__":
    main()

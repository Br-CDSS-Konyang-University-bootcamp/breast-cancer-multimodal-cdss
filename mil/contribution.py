"""조각별 기여 지도: 각 조각이 전이 확률을 올렸는지(빨강) 내렸는지(파랑)

배경 (강사님 제안, 2026-11-30): 우리 모델은 조각을 묶어서 한 번에 판정(attention MIL)하므로, 지금 히트맵은
'AI가 많이 본 곳'만 보여 주고 방향이 없다. 저위험 환자는 왜 저위험인지 볼 그림이 없었다.

계산 (다시 학습하지 않음)
  모델 내부 점수(로짓) = head(z),  z = Σᵢ aᵢ · hᵢ  (aᵢ: attention, hᵢ: 조각 i를 작게 줄인 특징)
  판정 층(head)이 선형이므로  로짓 = Σᵢ aᵢ · (w · hᵢ) + [임상 몫 w_c · g(임상)] + b
  → 조각 i의 몫 cᵢ = aᵢ · (w · hᵢ). 몫을 모두 더하면 로짓에서 고정값(b, 임상 몫)을 뺀 값과 정확히 같다 (근사 아님).
  cᵢ > 0: 전이 확률을 올린 조각(빨강), cᵢ < 0: 내린 조각(파랑). 시드 3개의 몫을 평균한다.
  Platt 보정은 로짓에 양수(a)를 곱하고 상수를 더하는 것이라 빨강 · 파랑 방향은 보정 뒤에도 같다.
  (화면의 확률은 시드별 확률을 평균한 뒤 보정한 값이라, 몫의 합이 화면 확률과 소수점까지 같지는 않다)

해석 주의: 몫은 '이 모델이 점수를 낼 때 그 조각이 쓰인 방향과 크기'이지, 그 자리에 전이 세포가 있다는 뜻이 아니다.
화면 문구는 "빨강 = 전이 확률을 올린 곳, 파랑 = 내린 곳 (설명용 · 진단 근거 아님)".
색의 진하기는 슬라이드마다 그 슬라이드에서 가장 큰 몫(99번째 백분위수) 기준이라, 환자끼리 색 진하기를 비교하지 않는다.
몫이 그 기준의 MIN_SHOW 미만인 조각은 칠하지 않는다 (거의 영향 없음).

출력: outputs/contribution/{run}/{split}/
- contrib_{pid}.png  : 슬라이드 썸네일 위 빨강 · 파랑 (결과 JSON slide_image.type = contribution)
- raised_{pid}.png   : 확률을 가장 많이 올린 조각 3장 (빨강 테두리)
- lowered_{pid}.png  : 확률을 가장 많이 내린 조각 3장 (파랑 테두리)
- values/{pid}.csv   : 조각별 x, y, attention, contribution
- summary.csv        : 환자별 로짓 · 고정값 · 올린 몫 합 · 내린 몫 합 · 분해 오차 확인
그림에는 BCNB 원본 조각이 들어가므로 GitHub에 올리지 않는다 (outputs/는 커밋 제외).

실행 (서버, module2 환경, GPU 0번 · CPU도 가능)
  CUDA_VISIBLE_DEVICES=0 python mil/contribution.py --limit 5        # 먼저 5명 시험
  CUDA_VISIBLE_DEVICES=0 python mil/contribution.py                  # 테스트 세트 전원 (전이 의심 · 저위험 모두)
  CUDA_VISIBLE_DEVICES=0 python mil/contribution.py --split val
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
from mil.final import FINAL_RUN, encoder_of, clinical_of
from wsi_pipeline.tissue import load_small, DOWN

Image.MAX_IMAGE_PIXELS = None
PATCH = 256
K_SHOW = 3          # 올린 · 내린 조각 확대 수 (결과 화면은 3장씩)
MIN_SHOW = 0.10     # 슬라이드 기준값의 10% 미만인 몫은 칠하지 않음
RED, BLUE = (220, 30, 30), (30, 80, 220)


def load_models(run, seeds, in_dim, clin_dim, device):
    import torch
    from mil.abmil import GatedABMIL
    models = []
    for s in seeds:
        m = GatedABMIL(in_dim=in_dim, clin_dim=clin_dim).to(device)
        m.load_state_dict(torch.load(OUT_DIR / "mil" / run / f"seed{s}.pt", map_location=device))
        models.append(m.eval())
    return models


def decompose(m, x, c=None):
    """한 모델에서 조각별 몫. 반환: (몫 (N,), attention (N,), 고정값 b, 임상 몫, 모델 로짓)"""
    import torch
    with torch.no_grad():
        logit, a, _ = m(x, c)
        h = m.fc(x)                                     # (N, hid) — eval 모드라 dropout 없음
        lin = m.head[1]                                 # head = [Dropout, Linear]
        w, b = lin.weight[0].detach(), lin.bias[0].item()
        hid = h.shape[1]
        contrib = a * (h @ w[:hid])                     # (N,)
        clin_term = (w[hid:] @ m.clin(c)) if m.clin is not None else torch.zeros((), device=x.device)
    return (contrib.cpu().numpy(), a.cpu().numpy(), float(b), float(clin_term), float(logit))


def draw_map(pid, coords, contrib, path):
    small, W, H = load_small(WSI_DIR / f"{pid}.jpg")
    base = Image.fromarray(small).convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    scale = np.percentile(np.abs(contrib), 99) or 1.0
    p = PATCH // DOWN
    for (x, y), v in zip(coords, contrib):
        s = min(abs(v) / scale, 1.0)
        if s < MIN_SHOW:
            continue
        d.rectangle([x // DOWN, y // DOWN, x // DOWN + p, y // DOWN + p],
                    fill=(RED if v > 0 else BLUE) + (int(50 + 170 * s),))
    Image.alpha_composite(base, layer).convert("RGB").save(path)


def draw_tiles(img, coords, idx, colour, path):
    if not len(idx):
        return False
    sheet = Image.new("RGB", (PATCH * len(idx), PATCH), "white")
    for j, i in enumerate(idx):
        x, y = coords[i]
        tile = img.crop((x, y, x + PATCH, y + PATCH))
        ImageDraw.Draw(tile).rectangle([0, 0, PATCH - 1, PATCH - 1], outline=colour, width=6)
        sheet.paste(tile, (PATCH * j, 0))
    sheet.save(path)
    return True


def main():
    import h5py
    import torch
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=FINAL_RUN)
    ap.add_argument("--split", choices=["val", "test"], default="test")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 이 수의 환자만 (시험용)")
    ap.add_argument("--no-figs", action="store_true", help="숫자(values · summary)만, 그림은 그리지 않음")
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    enc, clin_name = encoder_of(args.run), clinical_of(args.run)

    prm = json.load(open(OUT_DIR / "calibration" / args.run / "params.json"))
    pr = pd.read_csv(OUT_DIR / "mil" / args.run / f"{args.split}_pred.csv", dtype={"pid": str})
    p = np.clip(pr["p_mean"].to_numpy(), 1e-6, 1 - 1e-6)
    pr["p_cal"] = 1 / (1 + np.exp(-(prm["a"] * np.log(p / (1 - p)) + prm["b"])))
    if args.limit:
        pr = pr.head(args.limit)

    clin, clin_dim = None, 0
    if clin_name:
        from baselines.baseline_clinical import load_table, prepare, load_split
        from mil.train_mil import clinical_matrix
        d = prepare(load_table())
        d["split"] = d["pid"].map(load_split())
        clin, clin_dim = clinical_matrix(d, clin_name)
    fdir = OUT_DIR / f"features_{enc}"
    with h5py.File(fdir / f"{pr['pid'].iloc[0]}.h5", "r") as f:
        in_dim = f["features"].shape[1]
    models = load_models(args.run, args.seeds, in_dim, clin_dim, device)

    out = OUT_DIR / "contribution" / args.run / args.split
    (out / "values").mkdir(parents=True, exist_ok=True)
    print(f"장치: {device} | 모델 {args.run} (encoder {enc}, 임상 {clin_name or '없음'}) | {args.split} {len(pr)}명 | 저장: {out}")

    rows = []
    for n, r in enumerate(pr.itertuples(), 1):
        pid = r.pid
        with h5py.File(fdir / f"{pid}.h5", "r") as f:
            x = torch.from_numpy(f["features"][:]).float().to(device)
        c = torch.from_numpy(clin[pid]).float().to(device) if clin is not None else None
        parts = [decompose(m, x, c) for m in models]
        contrib = np.mean([q[0] for q in parts], axis=0)
        att = np.mean([q[1] for q in parts], axis=0)
        bias, clin_term, logit = (float(np.mean([q[k] for q in parts])) for k in (2, 3, 4))
        err = max(abs(q[0].sum() + q[2] + q[3] - q[4]) for q in parts)    # 몫의 합 + 고정값 = 로짓 확인

        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        assert len(coords) == len(contrib), f"{pid}: 좌표 {len(coords)}개와 조각 {len(contrib)}개 수가 다름"
        pd.DataFrame({"x": coords[:, 0], "y": coords[:, 1], "attention": att.round(6),
                      "contribution": contrib.round(6)}).to_csv(out / "values" / f"{pid}.csv", index=False)

        order = np.argsort(contrib)
        up = [i for i in order[::-1][:K_SHOW] if contrib[i] > 0]
        down = [i for i in order[:K_SHOW] if contrib[i] < 0]
        absc = np.abs(contrib)
        rows.append({"pid": pid, "y": int(r.y), "p_cal": round(float(r.p_cal), 3),
                     "risk_label": "전이 의심" if r.p_cal >= prm["threshold"] else "저위험",
                     "n_patches": len(contrib), "logit_mean": round(logit, 4), "bias": round(bias, 4),
                     "clin_term": round(clin_term, 4) if clin_name else None,
                     "sum_raised": round(float(contrib[contrib > 0].sum()), 4),
                     "sum_lowered": round(float(contrib[contrib < 0].sum()), 4),
                     "frac_raised_tiles": round(float((contrib > 0).mean()), 3),
                     "top10_share": round(float(np.sort(absc)[::-1][:10].sum() / max(absc.sum(), 1e-12)), 3),
                     "decomp_err": float(f"{err:.2e}")})

        if not args.no_figs:
            draw_map(pid, coords, contrib, out / f"contrib_{pid}.png")
            img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
            draw_tiles(img, coords, up, RED, out / f"raised_{pid}.png")
            draw_tiles(img, coords, down, BLUE, out / f"lowered_{pid}.png")
            del img
        if n % 20 == 0 or n == len(pr):
            print(f"  {n}/{len(pr)}")

    s = pd.DataFrame(rows)
    s.to_csv(out / "summary.csv", index=False)
    print(f"\n===== 조각별 기여 ({args.split} {len(s)}명) =====")
    print(f"분해 확인: 몫의 합 + 고정값과 모델 로짓의 최대 차이 {s['decomp_err'].max():.1e} (0에 가까워야 정상)")
    for lab, g in s.groupby("risk_label"):
        print(f"{lab} {len(g)}명 | 올린 몫 합 중앙값 {g['sum_raised'].median():+.2f} · 내린 몫 합 중앙값 "
              f"{g['sum_lowered'].median():+.2f} | 빨강 조각 비율 중앙값 {g['frac_raised_tiles'].median():.0%} | "
              f"상위 10조각이 차지하는 몫 중앙값 {g['top10_share'].median():.0%}")
    print("색 진하기는 슬라이드마다 따로 맞춘 것이라 환자끼리 비교하지 않음 | 저장 위치:", out)


if __name__ == "__main__":
    main()

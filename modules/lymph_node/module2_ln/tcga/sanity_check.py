"""TCGA 외부 검증 확인 (평가 뒤, 결과를 바꾸지 않음 · 라벨을 보지 않음)

TCGA AUC가 0.545로 낮게 나와, 코드 문제(조각 위치 · 배율이 틀림)인지 데이터 차이인지 가르기 위한 확인.
1. 조각 모양: 무작위 TCGA 슬라이드 N장에서 실제로 잘린 조각(256px, 목표 배율)을 BCNB 학습 조각과 나란히 → 핵 크기 · 조직 비교
2. 조각 위치: 슬라이드 썸네일 위에 쓴 조각(파랑)과 attention 상위 10개(빨강)
3. AI가 종양을 봤나: 모듈 1의 TCGA 특징 파일에 종양 타일 표시(tumor_tile)가 있으면, 우리 조각 중심이 모듈 1 종양 타일 안에 드는
   비율을 '전체 조각' vs 'attention 상위 10%'로 비교 (모듈 1 파일 형식이 다르면 파일 구조만 출력)
+ h5의 좌표가 조각 좌표 파일과 같은 순서인지 확인

출력: outputs/tcga/sanity/ (그림 · tumor_overlap.csv). TCGA는 공개 데이터지만 BCNB 조각이 섞인 그림은 올리지 않는다.
실행 (module2 환경): python tcga/sanity_check.py            (CPU 가능, 몇 분)
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR, WSI_DIR, COORDS_DIR
from baselines.baseline_clinical import load_split
from mil.abmil import GatedABMIL
from tcga.common import TCGA_DIR, PATCH, SlideReader, load_cohort

Image.MAX_IMAGE_PIXELS = None
M1_FEAT = Path.home() / "team_project_final/data/sj/tcga_all/features"
SEEDS, N_SHOW = [0, 1, 2], 8


def attention(pid, device):
    import h5py
    import torch
    with h5py.File(TCGA_DIR / "features_hoptimus0" / f"{pid}.h5", "r") as f:
        x = torch.from_numpy(f["features"][:]).float().to(device)
        xy = f["coords"][:]
    atts = []
    with torch.no_grad():
        for s in SEEDS:
            m = GatedABMIL(in_dim=1536).to(device)
            m.load_state_dict(torch.load(OUT_DIR / "mil" / "all_hoptimus0" / f"seed{s}.pt", map_location=device))
            atts.append(m.eval()(x)[1].cpu().numpy())
    return np.mean(atts, axis=0), xy


def module1_tumor(pid, mpp0):
    """모듈 1 특징 파일에서 (좌표 level 0, 타일 크기 level 0, 종양 여부). 없거나 형식이 다르면 None과 설명"""
    import h5py
    files = sorted(M1_FEAT.glob(f"{pid}*.h5")) if M1_FEAT.exists() else []
    if not files:
        return None, "모듈 1 파일 없음"
    with h5py.File(files[0], "r") as f:
        keys = {k: (f[k].shape if hasattr(f[k], "shape") else "group") for k in f.keys()}
        attrs = dict(f.attrs)
        if "coords" not in f or "tumor_tile" not in f:
            return None, f"형식 다름: {files[0].name} 키 {keys} 속성 {attrs}"
        xy, tumor = f["coords"][:], f["tumor_tile"][:].astype(bool).ravel()
    tile_px = float(attrs.get("tile", attrs.get("patch_size", 512)))
    tile_mpp = float(attrs.get("mpp", 0.25))
    return (xy, tile_px * tile_mpp / mpp0, tumor), f"{files[0].name}, 키 {list(keys)}"


def in_tumor(centers, m1):
    xy, size0, tumor = m1
    t = xy[tumor]
    if not len(t):
        return np.zeros(len(centers), bool)
    out = np.zeros(len(centers), bool)
    for i in range(0, len(centers), 2048):
        c = centers[i:i + 2048, None, :]
        out[i:i + 2048] = ((c >= t[None]) & (c < t[None] + size0)).all(-1).any(1)
    return out


def main():
    import torch
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-slides", type=int, default=6)
    ap.add_argument("--overlap-slides", type=int, default=100, help="종양 겹침을 계산할 슬라이드 수 (무작위)")
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rng = np.random.default_rng(0)
    out = TCGA_DIR / "sanity"
    out.mkdir(parents=True, exist_ok=True)
    d = load_cohort()
    have = {p.stem for p in (TCGA_DIR / "features_hoptimus0").glob("*.h5")}
    d = d[d["pid"].isin(have)].reset_index(drop=True)

    # BCNB 학습 조각 (비교용, 무작위 8장)
    split = load_split()
    train = [p for p, s in split.items() if s == "train"]
    bcnb_tiles = []
    for pid in rng.choice(train, N_SHOW, replace=False):
        c = pd.read_csv(COORDS_DIR / f"{pid}.csv")
        x, y = c.iloc[rng.integers(len(c))]
        bcnb_tiles.append(Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB").crop((x, y, x + PATCH, y + PATCH)))

    pick = d.iloc[sorted(rng.choice(len(d), min(args.n_slides, len(d)), replace=False))]
    for r in pick.itertuples():
        att, xy = attention(r.pid, device)
        c = pd.read_csv(TCGA_DIR / "coords" / f"{r.pid}.csv")
        assert (c[["x", "y"]].to_numpy() == xy).all(), f"{r.pid}: h5 좌표와 조각 좌표 순서가 다름"
        size0 = float(c["size0"].iloc[0])
        rd = SlideReader(r.slide)
        top = np.argsort(att)[::-1][:N_SHOW]
        rnd = rng.choice(len(xy), N_SHOW, replace=False)
        sheet = Image.new("RGB", (PATCH * N_SHOW, PATCH * 3), "white")
        for row, tiles in enumerate([[rd.read_patch(*xy[i], size0) for i in rnd], [rd.read_patch(*xy[i], size0) for i in top], bcnb_tiles]):
            for j, tl in enumerate(tiles):
                sheet.paste(tl, (PATCH * j, PATCH * row))
        sheet.save(out / f"tiles_{r.pid}.png")                     # 1줄 TCGA 무작위 · 2줄 TCGA attention 상위 · 3줄 BCNB 학습
        f = max(rd.width, rd.height) / 2000
        th = Image.fromarray(rd.thumbnail(f))
        dr = ImageDraw.Draw(th)
        s = max(1, size0 / f)
        for i, (x, y) in enumerate(xy):
            dr.rectangle([x / f, y / f, x / f + s, y / f + s], outline=(60, 90, 230))
        for i in np.argsort(att)[::-1][:10]:
            x, y = xy[i]
            dr.rectangle([x / f, y / f, x / f + s, y / f + s], outline=(230, 20, 20), width=3)
        th.save(out / f"map_{r.pid}.png")
        rd.close()
        print(f"  {r.pid}: 조각 {len(xy)}장, 조각 크기 level0 {size0:.0f}px (mpp {r.mpp_x})")

    # AI가 종양을 봤나 (모듈 1 종양 타일)
    rows = []
    sub = d.iloc[sorted(rng.choice(len(d), min(args.overlap_slides, len(d)), replace=False))]
    for r in sub.itertuples():
        m1, note = module1_tumor(r.pid, float(r.mpp_x))
        if m1 is None:
            print("모듈 1 종양 표시를 쓸 수 없음:", note)
            break
        att, xy = attention(r.pid, device)
        size0 = float(pd.read_csv(TCGA_DIR / "coords" / f"{r.pid}.csv")["size0"].iloc[0])
        tin = in_tumor(xy + size0 / 2, m1)
        k = max(5, int(round(0.1 * len(att))))
        top = np.argsort(att)[::-1][:k]
        rows.append({"pid": r.pid, "n": len(att), "tumor_all": tin.mean(), "tumor_top": tin[top].mean()})
    if rows:
        t = pd.DataFrame(rows)
        t.to_csv(out / "tumor_overlap.csv", index=False)
        print(f"\n[AI가 종양을 봤나] 슬라이드 {len(t)}장 | 모듈 1 종양 타일 안 비율: 전체 조각 {t['tumor_all'].median():.1%} "
              f"vs attention 상위 10% {t['tumor_top'].median():.1%} | 상위가 더 높은 슬라이드 {(t['tumor_top'] > t['tumor_all']).mean():.0%}")
        print("  (BCNB에서는 상위 10% 조각이 종양 표시와 3.2배 더 겹쳤음)")
    print("그림: tiles_*.png (1줄 TCGA 무작위 · 2줄 TCGA AI가 많이 본 조각 · 3줄 BCNB 학습 조각), map_*.png | 저장:", out)


if __name__ == "__main__":
    main()

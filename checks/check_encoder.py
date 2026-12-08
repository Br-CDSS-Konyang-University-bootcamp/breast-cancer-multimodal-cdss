"""encoder가 BCNB 사진을 제대로 읽는지 확인 (전체 특징 추출 전에 한 번)

방법
- 학습 세트 슬라이드 N장에서 '종양 조각'(종양 표시 다각형 안)과
  '비종양 조각'(종양 표시에서 FAR 픽셀 이상 떨어진 조직 칸)을 같은 수만큼 고른다.
  종양 표시가 일부에만 그려져 있어서, 표시 바로 옆 조각은 실제로 종양일 수 있으므로 멀리 떨어진 것만 쓴다.
- encoder(ResNet50, H-optimus-0) × 배율 조정(x1: 256 그대로, x0.5: 512를 잘라 절반으로)마다 특징을 뽑고,
  특징만으로 종양/비종양을 맞히는 로지스틱 회귀의 AUC를 슬라이드 단위 5겹 교차검증으로 잰다.
- 색 보정(Macenko)은 이 확인에서는 하지 않는다.

결과
- outputs/encoder_check/result.csv  : encoder · 배율별 AUC 평균 ± 표준편차, 조각 100장당 시간
- outputs/encoder_check/samples_{배율}.png : 종양(위) · 비종양(아래) 조각 예시 (눈으로 확인)
- outputs/encoder_check/features_{encoder}_{배율}.npz : 뽑은 특징 (BCNB 파생물, 커밋 금지)

실행 예
  python checks/check_encoder.py                      # 두 encoder, 두 배율, 슬라이드 40장
  python checks/check_encoder.py --encoders resnet50  # GPU 없이 먼저 돌려 볼 때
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
from config import WSI_DIR, SPLIT_DIR, COORDS_DIR, OUT_DIR
from wsi_pipeline.encoders import load_encoder, embed_uint8

Image.MAX_IMAGE_PIXELS = None
PATCH = 256
FAR = 1024                      # 비종양 조각은 종양 표시에서 이만큼(픽셀) 이상 떨어진 것만
EXCLUDE = {"346"}               # 주석 좌표가 이미지 밖
SCALES = {"x1": 1, "x0.5": 2}   # 잘라 낼 크기 = PATCH × 배수, 224로 줄여 encoder에 넣음
OUT = OUT_DIR / "encoder_check"


# ---------- 조각 고르기 (torch 없이 동작) ----------
def load_polygons(pid):
    ann = json.loads((WSI_DIR / f"{pid}.json").read_text(encoding="utf-8"))
    return [np.asarray(r["vertices"], dtype=float) for r in ann.get("positive", []) if len(r["vertices"]) >= 3]


def inside(pt, poly):
    """점이 다각형 안에 있는지 (ray casting)"""
    x, y = pt
    xs, ys = poly[:, 0], poly[:, 1]
    xj, yj = np.roll(xs, 1), np.roll(ys, 1)
    cross = ((ys > y) != (yj > y)) & (x < (xj - xs) * (y - ys) / (yj - ys + 1e-12) + xs)
    return bool(cross.sum() % 2)


def edge_distance(pt, poly):
    """점과 다각형 테두리 사이의 최소 거리"""
    p = np.asarray(pt, dtype=float)
    a, b = poly, np.roll(poly, -1, axis=0)
    ab = b - a
    t = np.clip(((p - a) * ab).sum(1) / ((ab ** 2).sum(1) + 1e-12), 0, 1)
    return float(np.min(np.linalg.norm(a + t[:, None] * ab - p, axis=1)))


def pick_patches(coords, polys, per_class, rng):
    """좌표 목록에서 종양 / 비종양 조각을 같은 수만큼 고른다. 반환: [(x, y, 1 또는 0), ...]"""
    tumor, normal = [], []
    for x, y in coords:
        c = (x + PATCH / 2, y + PATCH / 2)
        if any(inside(c, p) for p in polys):
            tumor.append((x, y))
        elif min(edge_distance(c, p) for p in polys) >= FAR:
            normal.append((x, y))
    n = min(len(tumor), len(normal), per_class)
    if n == 0:
        return []
    ti = rng.choice(len(tumor), n, replace=False)
    ni = rng.choice(len(normal), n, replace=False)
    return [(*tumor[i], 1) for i in ti] + [(*normal[i], 0) for i in ni]


def crop(img, x, y, mult):
    """(x, y) 패치 중심을 기준으로 PATCH × mult 크기를 잘라 224로 줄인다. 이미지 밖이면 None"""
    size = PATCH * mult
    cx, cy = x + PATCH // 2, y + PATCH // 2
    left, top = cx - size // 2, cy - size // 2
    if left < 0 or top < 0 or left + size > img.width or top + size > img.height:
        return None
    return img.crop((left, top, left + size, top + size)).resize((224, 224), Image.BILINEAR)


# ---------- encoder (wsi_pipeline/encoders.py 공용) ----------
def embed(model, mean, std, images, device, batch=32):
    arr = np.stack([np.asarray(im) for im in images])
    return np.concatenate([embed_uint8(model, arr[i:i + batch], mean, std, device) for i in range(0, len(arr), batch)])


# ---------- 평가 ----------
def evaluate(X, y, groups):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    aucs = []
    for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.1))
        clf.fit(X[tr], y[tr])
        aucs.append(roc_auc_score(y[te], clf.predict_proba(X[te])[:, 1]))
    return float(np.mean(aucs)), float(np.std(aucs))


def save_samples(images, labels, path, n=8):
    t = [im for im, l in zip(images, labels) if l == 1][:n]
    f = [im for im, l in zip(images, labels) if l == 0][:n]
    sheet = Image.new("RGB", (224 * n, 448), "white")
    for i, im in enumerate(t):
        sheet.paste(im, (224 * i, 0))
    for i, im in enumerate(f):
        sheet.paste(im, (224 * i, 224))
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slides", type=int, default=40)
    ap.add_argument("--per-class", type=int, default=20, help="슬라이드당 종양 · 비종양 조각 수")
    ap.add_argument("--encoders", nargs="+", default=["resnet50", "hoptimus0"])
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("장치:", device)
    rng = np.random.default_rng(args.seed)
    OUT.mkdir(parents=True, exist_ok=True)

    train_ids = (SPLIT_DIR / "train_id.txt").read_text().split()
    cands = [p for p in train_ids if p not in EXCLUDE and (COORDS_DIR / f"{p}.csv").exists()]
    rng.shuffle(cands)

    # 1) 조각 고르고 잘라 두기 (배율마다)
    crops = {s: [] for s in SCALES}
    labels, groups, used = [], [], []
    for pid in cands:
        if len(used) >= args.slides:
            break
        polys = load_polygons(pid)
        if not polys:
            continue
        coords = pd.read_csv(COORDS_DIR / f"{pid}.csv")[["x", "y"]].to_numpy()
        picks = pick_patches(coords, polys, args.per_class, rng)
        if not picks:
            continue
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")   # 슬라이드는 한 번만 연다
        for x, y, lab in picks:
            cs = {s: crop(img, x, y, m) for s, m in SCALES.items()}
            if any(c is None for c in cs.values()):
                continue
            for s in SCALES:
                crops[s].append(cs[s])
            labels.append(lab)
            groups.append(pid)
        used.append(pid)
        print(f"{len(used)}/{args.slides} 슬라이드 {pid}: 조각 {len(picks)}개")
    y, g = np.array(labels), np.array(groups)
    print(f"\n총 조각 {len(y)}개 (종양 {int(y.sum())}, 비종양 {int((y == 0).sum())}), 슬라이드 {len(used)}장")
    for s in SCALES:
        save_samples(crops[s], labels, OUT / f"samples_{s}.png")

    # 2) encoder × 배율마다 특징 → AUC
    rows = []
    for name in args.encoders:
        model, mean, std = load_encoder(name, device)
        for s in SCALES:
            t0 = time.time()
            X = embed(model, mean, std, crops[s], device)
            sec100 = (time.time() - t0) / len(X) * 100
            np.savez_compressed(OUT / f"features_{name}_{s}.npz", X=X, y=y, groups=g)
            mean, std = evaluate(X, y, g)
            rows.append({"encoder": name, "scale": s, "dim": X.shape[1], "auc_mean": round(mean, 3),
                         "auc_std": round(std, 3), "sec_per_100": round(sec100, 2)})
            print(f"{name:10s} {s:5s} | 특징 {X.shape[1]}차원 | AUC {mean:.3f} ± {std:.3f} | 조각 100장당 {sec100:.1f}초")
        del model
        if device == "cuda":
            torch.cuda.empty_cache()

    pd.DataFrame(rows).to_csv(OUT / "result.csv", index=False)
    print("\n저장 위치:", OUT)


if __name__ == "__main__":
    main()

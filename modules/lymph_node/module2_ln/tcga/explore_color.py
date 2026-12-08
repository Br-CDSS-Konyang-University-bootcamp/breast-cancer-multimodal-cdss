"""TCGA 탐색 분석 E2: 색을 BCNB에 맞추면 나아지는가 (정식 결과 AUC 0.545는 바꾸지 않음)

배경: 확인 그림에서 TCGA는 진한 분홍(에오신) · 선명한 보라 핵, BCNB는 옅고 회색빛이었다. E1(종양 조각만)은
AUC +0.018로 거의 변화가 없어, 남은 유력 원인은 염색 색 차이다.

규칙 (2026-11-27, 결과를 보기 전에 정함)
- 대상 · 조각: E1과 같은 환자(tcga/explore_tumor_only.py 결과)와 같은 종양 조각 (모듈 1 AI 종양 판정 안, 20장 이상)
- 색 맞추기 (Reinhard, LAB 색 공간): 기준 = BCNB 학습 세트 슬라이드 200장 × 조각 20장의 조직 픽셀 LAB 평균 · 표준편차.
  TCGA는 슬라이드마다 종양 조각 전체의 조직 픽셀로 평균 · 표준편차를 구해, 조직 픽셀만 기준에 맞춘다 (배경은 그대로).
  조직 픽셀 = 어둡거나(L < 200) 색이 있는(채도 > 8) 픽셀, 아주 어두운 것(L ≤ 20, 잉크)은 제외 (OpenCV LAB, 0–255).
  (11-27 처음 판: L < 215만 조직으로 봐서, 색이 옅은 BCNB에서는 핵만 남아 기준 색이 파랗게 됨 → 고침.
   그래서 기준 파일 이름을 color_ref_v2.json, 특징 폴더를 ..._reinhard_v2_tumor로 바꿔 처음 판 결과와 섞이지 않게 함)
- 그 뒤는 같음: 256 → 224, H-optimus-0, BCNB 사진만 모델 all_hoptimus0 · 보정 · 임계값 그대로
- 주 비교: 같은 환자에서 E2(색 맞춤 + 종양만) vs E1(종양만) AUC 차이, 짝지은 bootstrap 2,000회. 전체 조각(정식)과도 함께 표시
- 화질 차이(BCNB가 더 흐림 · JPG 압축)는 다루지 않는다 (원인을 하나씩 가르기 위해)

출력: outputs/tcga/eval/color_ref.json, outputs/tcga/features_hoptimus0_reinhard_tumor/{pid}.h5,
      outputs/tcga/eval/explore_color.csv · explore_color_result.csv, eval/color_examples.png (색 맞추기 전후 조각 예시)
실행 (module2 환경, GPU · 약 1시간, tmux 안에서):
  CUDA_VISIBLE_DEVICES=0 python tcga/explore_color.py --limit 3     # 먼저 3명 (시간 · 그림 확인)
  CUDA_VISIBLE_DEVICES=0 python tcga/explore_color.py               # 전체 (끝난 환자는 건너뜀) → 평가까지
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
from baselines.baseline_clinical import load_split, metrics_at
from mil.abmil import GatedABMIL
from mil.calibrate import logit, sigmoid
from tcga.common import TCGA_DIR, PATCH, SlideReader, load_cohort
from tcga.sanity_check import module1_tumor, in_tumor
from wsi_pipeline.encoders import load_encoder, embed_uint8

Image.MAX_IMAGE_PIXELS = None
RUN, SEEDS, N_BOOT, SIZE = "all_hoptimus0", [0, 1, 2], 2000, 224
DARK, BRIGHT, CHROMA = 20, 200, 8   # OpenCV LAB (0–255): 조직 = DARK < L 이고 (L < BRIGHT 또는 채도 > CHROMA)
REF_SLIDES, REF_TILES = 200, 20
EVAL = TCGA_DIR / "eval"
FEAT = TCGA_DIR / "features_hoptimus0_reinhard_v3_tumor"   # v3: 통계 float64로 고침


def tissue(lab):
    """LAB(…, 3) → 조직 픽셀 여부: 어둡거나 색이 있는 곳 (흰 · 회색 배경과 검은 잉크 제외)"""
    L = lab[..., 0]
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    return (L > DARK) & ((L < BRIGHT) | (chroma > CHROMA))


def lab_stats(tiles, report=False):
    """여러 조각(uint8 RGB)의 조직 픽셀 LAB 평균 · 표준편차.
    조각마다 개수 · 합 · 제곱합을 float64로 더한다 (11-27: 픽셀 수억 개를 float32로 한 번에 평균내 값이 망가졌음)"""
    import cv2
    n, s, ss, n_all = 0, np.zeros(3), np.zeros(3), 0
    for t in tiles:
        lab = cv2.cvtColor(np.asarray(t, np.uint8), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float64)
        v = lab[tissue(lab)]
        n += len(v)
        s += v.sum(0)
        ss += (v ** 2).sum(0)
        n_all += len(lab)
    mu = s / max(n, 1)
    sd = np.sqrt(np.maximum(ss / max(n, 1) - mu ** 2, 0)) + 1e-6
    mu, sd = mu.astype(np.float32), sd.astype(np.float32)
    if report:
        return mu, sd, n / max(n_all, 1)
    return mu, sd


def lab_to_rgb(mu):
    import cv2
    return cv2.cvtColor(np.clip(np.array(mu, np.float32), 0, 255).astype(np.uint8).reshape(1, 1, 3), cv2.COLOR_LAB2RGB).ravel()


def reinhard(tile, mu_s, sd_s, mu_r, sd_r):
    import cv2
    lab = cv2.cvtColor(np.asarray(tile, np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    m = tissue(lab)
    lab[m] = (lab[m] - mu_s) / sd_s * sd_r + mu_r
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


def bcnb_reference(rng):
    f = EVAL / "color_ref_v3.json"
    if f.exists():
        return json.load(open(f))
    train = [p for p, s in load_split().items() if s == "train"]
    tiles = []
    for pid in rng.choice(train, min(REF_SLIDES, len(train)), replace=False):
        c = pd.read_csv(COORDS_DIR / f"{pid}.csv")
        img = Image.open(WSI_DIR / f"{pid}.jpg").convert("RGB")
        for x, y in c.sample(min(REF_TILES, len(c)), random_state=int(rng.integers(1 << 30)))[["x", "y"]].to_numpy():
            tiles.append(np.asarray(img.crop((x, y, x + PATCH, y + PATCH))))
        del img
    mu, sd, frac = lab_stats(tiles, report=True)
    ref = {"mu": mu.tolist(), "sd": sd.tolist(), "n_tiles": len(tiles), "tissue_px_frac": round(frac, 3)}
    json.dump(ref, open(f, "w"), indent=2)
    print(f"BCNB 색 기준: 조각 {len(tiles)}장, 조직 픽셀 {frac:.0%} | LAB 평균 {np.round(mu, 1)} 표준편차 {np.round(sd, 1)} "
          f"| 평균색 RGB {lab_to_rgb(mu)} (옅은 분홍 · 보라 계열이어야 정상)")
    return ref


class TumorTiles:
    """환자 하나 = 항목 하나: 종양 조각 읽기 → 슬라이드 색 통계 → 색 맞추기 → 224"""

    def __init__(self, rows, ref):
        self.rows, self.mu_r, self.sd_r = rows, np.array(ref["mu"], np.float32), np.array(ref["sd"], np.float32)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        pid, slide, mpp = self.rows[i]
        t0 = time.time()
        try:
            import h5py
            with h5py.File(TCGA_DIR / "features_hoptimus0" / f"{pid}.h5", "r") as f:
                xy = f["coords"][:]
            size0 = float(pd.read_csv(TCGA_DIR / "coords" / f"{pid}.csv")["size0"].iloc[0])
            m1, _ = module1_tumor(pid, mpp)
            keep = in_tumor(xy + size0 / 2, m1)
            rd = SlideReader(slide)
            raw = [np.asarray(rd.read_patch(x, y, size0)) for x, y in xy[keep]]
            rd.close()
            mu_s, sd_s = lab_stats(raw)
            done = [reinhard(t, mu_s, sd_s, self.mu_r, self.sd_r) for t in raw]
            note = f"평균색 RGB 전 {lab_to_rgb(mu_s)} → 후 {lab_to_rgb(lab_stats(done)[0])}"
            out = np.stack([np.asarray(Image.fromarray(d).resize((SIZE, SIZE), Image.BILINEAR)) for d in done])
            return pid, out, xy[keep], raw[:4], time.time() - t0, note
        except BaseException as e:
            return pid, None, None, None, time.time() - t0, f"오류 {type(e).__name__}: {e}"[:200]


def keep_as_is(item):
    return item


def extract(rows, ref, args, device):
    import h5py
    from torch.utils.data import DataLoader
    FEAT.mkdir(parents=True, exist_ok=True)
    todo = [r for r in rows if not (FEAT / f"{r[0]}.h5").exists()]
    print(f"색 맞춘 종양 조각 특징: 대상 {len(rows)}명 중 남은 {len(todo)}명")
    if not todo:
        return
    model, mean, std = load_encoder("hoptimus0", device)
    loader = DataLoader(TumorTiles(todo, ref), batch_size=None, num_workers=args.workers, collate_fn=keep_as_is,
                        prefetch_factor=2 if args.workers else None)
    examples, t_start = [], time.time()
    for k, (pid, patches, xy, raw, sec, note) in enumerate(loader, 1):
        if patches is None:
            print(f"{k}/{len(todo)} {pid}: {note}")
            continue
        feats = np.concatenate([embed_uint8(model, patches[i:i + args.batch], mean, std, device)
                                for i in range(0, len(patches), args.batch)])
        tmp = FEAT / f"{pid}.tmp"
        with h5py.File(tmp, "w") as f:
            f.create_dataset("features", data=feats.astype(np.float16))
            f.create_dataset("coords", data=xy)
            f.attrs.update({"color_norm": "reinhard_to_bcnb_train", "tiles": "module1_tumor"})
        tmp.replace(FEAT / f"{pid}.h5")
        if len(examples) < 4:
            examples.append((raw[:4], patches[:4]))
        m = (time.time() - t_start) / 60
        print(f"{k}/{len(todo)} {pid}: 종양 조각 {len(patches)}장 | {note} | 읽기 · 색 {sec:.0f}초 | 경과 {m:.1f}분, 남은 예상 {m / k * (len(todo) - k):.0f}분")
    if examples:                                   # 색 맞추기 전(위) · 후(아래) 예시
        sheet = Image.new("RGB", (SIZE * 16, SIZE * 2), "white")
        j = 0
        for raw, done in examples:
            for a, b in zip(raw, done):
                sheet.paste(Image.fromarray(a).resize((SIZE, SIZE)), (SIZE * j, 0))
                sheet.paste(Image.fromarray(b), (SIZE * j, SIZE))
                j += 1
        sheet.save(EVAL / "color_examples.png")


def evaluate(e1, device):
    import h5py
    import torch
    from sklearn.metrics import roc_auc_score
    prm = json.load(open(OUT_DIR / "calibration" / RUN / "params.json"))
    models = []
    for s in SEEDS:
        m = GatedABMIL(in_dim=1536).to(device)
        m.load_state_dict(torch.load(OUT_DIR / "mil" / RUN / f"seed{s}.pt", map_location=device))
        models.append(m.eval())
    ps = []
    with torch.no_grad():
        for pid in e1["pid"]:
            f = FEAT / f"{pid}.h5"
            if not f.exists():
                ps.append(np.nan)
                continue
            with h5py.File(f, "r") as h:
                x = torch.from_numpy(h["features"][:]).float().to(device)
            ps.append(float(np.mean([torch.sigmoid(mm(x)[0]).item() for mm in models])))
    d = e1.assign(p_color=ps).dropna(subset=["p_color"])
    d["pc_color"] = sigmoid(prm["a"] * logit(d["p_color"].to_numpy()) + prm["b"])
    d.to_csv(EVAL / "explore_color.csv", index=False)

    y = d["y"].to_numpy()
    rng = np.random.default_rng(0)
    diffs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            diffs.append(roc_auc_score(y[i], d["p_color"].to_numpy()[i]) - roc_auc_score(y[i], d["p_tumor"].to_numpy()[i]))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    res = []
    for c, pc, lab in [("p_full", "pc_full", "전체 조각 (정식 입력)"), ("p_tumor", "pc_tumor", "종양 조각만 (E1)"),
                       ("p_color", "pc_color", "종양 조각 + 색 맞춤 (E2)")]:
        mt = metrics_at(y, d[pc].to_numpy(), prm["threshold"])
        res.append({"input": lab, "n": len(y), "n_pos": int(y.sum()), "auc": round(roc_auc_score(y, d[c]), 3),
                    "sens": round(mt["sens"], 3), "spec": round(mt["spec"], 3), "npv": round(mt["npv"], 3),
                    "mean_p_cal": round(float(d[pc].mean()), 3)})
    r = pd.DataFrame(res)
    r.to_csv(EVAL / "explore_color_result.csv", index=False)
    print("\n===== 탐색 E2: 종양 조각 + 색을 BCNB에 맞춤 — 정식 결과 아님 =====")
    print(f"대상 {len(d)}명 (N+ {int(y.sum())})")
    print(r.to_string(index=False))
    diff = res[2]["auc"] - res[1]["auc"]
    print(f"AUC 차이 (E2 − E1) {diff:+.3f} (95% 구간 {lo:+.3f} ~ {hi:+.3f}) → {'차이 있음' if lo > 0 or hi < 0 else '차이 있다고 말할 수 없음'}")
    print("참고: 정식 외부 검증 AUC 0.545 · BCNB 테스트 0.765 | 색 맞추기 예시: eval/color_examples.png")


def main():
    import torch
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--batch", type=int, default=128)
    args = ap.parse_args()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rng = np.random.default_rng(0)
    EVAL.mkdir(parents=True, exist_ok=True)

    ref = bcnb_reference(rng)
    e1 = pd.read_csv(EVAL / "explore_tumor_only.csv")
    info = load_cohort().set_index("pid")
    rows = [(p, info.loc[p, "slide"], float(info.loc[p, "mpp_x"])) for p in e1["pid"]]
    if args.limit:
        rows = rows[:args.limit]
    extract(rows, ref, args, device)
    if args.limit:
        print("시험 끝: 예시 그림(eval/color_examples.png)을 확인한 뒤 --limit 없이 전체를 돌리세요.")
        return
    evaluate(e1, device)


if __name__ == "__main__":
    main()

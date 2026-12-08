"""3구간 학습: 생검 슬라이드 특징 (+ 임상 5개) → 림프절 전이 개수 구간 (N0 / N+ 1–2개 / N+ 3개 이상)

왜 하나
- '전이 의심'이 나와도 1–2개인지 3개 이상인지에 따라 수술 범위 · 방사선 계획 이야기가 달라진다.
- 결과 JSON의 bin_probs 칸을 채운다.

규칙 (2026-11-17, 결과를 보기 전에 정함)
- 이진 모델(최종 all_hoptimus0_clin5)과 같은 조건: 조직 전체 패치, 임상 5개, 같은 학습 제외 6장, 같은 학습 설정
  (Adam lr 1e-4 · wd 1e-5, 인내 10, 시드 0 · 1 · 2, 큰 슬라이드 4,096조각). 바꾸는 것은 출력 3개 + 가중 교차 엔트로피뿐.
- 가중치: 구간별 (학습 환자 수 / (3 × 그 구간 환자 수)) → 적은 구간(3개 이상)을 덜 무시하게.
- 조기 종료와 설정 선택은 검증 세트의 3구간 macro AUC(구간마다 '이 구간 vs 나머지' AUC의 평균)로만.
- 테스트는 --eval-test를 줄 때만 계산한다 (bins.py로 검증 보정까지 끝낸 뒤, 마지막에 한 번).
- 이 모델의 3구간 확률을 그대로 화면에 쓰지 않는다. 'N+ 중 3개 이상일 확률'만 가져와 이진 모델의 확률과 합친다 (bins.py).

출력: outputs/mil3/{patches}_{encoder}[_{clinical}]/
- seed{n}.pt, log_seed{n}.csv
- val_pred.csv / test_pred.csv : 환자별 y3(0 · 1 · 2)와 구간 확률 (시드 평균 p0_mean · p1_mean · p2_mean, 시드별 열)
- result.csv                   : 시드별 · 앙상블 검증 macro AUC

실행 (서버, GPU 1번, module2 환경)
  CUDA_VISIBLE_DEVICES=1 python mil/train_3class.py --seeds 0 --epochs 2     # 먼저 짧게 시험
  CUDA_VISIBLE_DEVICES=1 python mil/train_3class.py
  CUDA_VISIBLE_DEVICES=1 python mil/train_3class.py --eval-test              # 마지막에 테스트
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import OUT_DIR
from baselines.baseline_clinical import load_table, prepare, load_split, FEATURES
from mil.abmil import GatedABMIL
from mil.train_mil import load_bags, clinical_matrix, train_excluded

CLASSES = ["N0", "N+(1-2)", "N+(>2)"]


def to_3class(aln):
    """BCNB 'ALN status' 값 → 0 (N0) · 1 (1–2개) · 2 (3개 이상). 모르는 값이 있으면 멈춘다"""
    s = aln.astype(str).str.strip().str.upper().str.replace(" ", "").str.replace("–", "-")
    y = pd.Series(np.nan, index=aln.index)
    y[s == "N0"] = 0
    y[s.str.contains("1-2", regex=False)] = 1
    y[s.str.contains(">2", regex=False) | s.str.contains("≥3", regex=False)] = 2
    if y.isna().any():
        raise SystemExit(f"3구간으로 바꾸지 못한 ALN 값: {sorted(aln[y.isna()].astype(str).unique())} → to_3class()를 고치세요")
    return y.astype(int)


def macro_auc(y, P):
    from sklearn.metrics import roc_auc_score
    return roc_auc_score(y, P, multi_class="ovr", average="macro")


def make_model(bags, clin_dim, device):
    return GatedABMIL(in_dim=next(iter(bags.values())).shape[1], clin_dim=clin_dim, n_out=3).to(device)


@torch.no_grad()
def predict(model, bags, pids, device, clin=None):
    model.eval()
    out = []
    for pid in pids:
        x = torch.from_numpy(bags[pid]).float().to(device)
        c = torch.from_numpy(clin[pid]).to(device) if clin is not None else None
        logit, _, _ = model(x, c)
        out.append(torch.softmax(logit, dim=-1).cpu().numpy())
    return np.array(out)                                       # (환자 수, 3)


def run_seed(seed, data, bags, clin, clin_dim, args, device, out):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_p, tr_y = data["train"]
    va_p, va_y = data["val"]
    model = make_model(bags, clin_dim, device)
    opt = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.wd)
    counts = np.bincount(tr_y, minlength=3)
    w = torch.tensor(len(tr_y) / (3 * np.maximum(counts, 1)), dtype=torch.float32, device=device)
    loss_fn = torch.nn.CrossEntropyLoss(weight=w)

    best, best_ep, log = -1.0, -1, []
    for ep in range(1, args.epochs + 1):
        model.train()
        losses = []
        for i in rng.permutation(len(tr_p)):
            x = bags[tr_p[i]]
            if len(x) > args.max_patches:
                x = x[rng.choice(len(x), args.max_patches, replace=False)]
            x = torch.from_numpy(x).float().to(device)
            c = torch.from_numpy(clin[tr_p[i]]).to(device) if clin is not None else None
            logit, _, _ = model(x, c)
            loss = loss_fn(logit.unsqueeze(0), torch.tensor([int(tr_y[i])], device=device))
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(loss.item())
        val_auc = macro_auc(va_y, predict(model, bags, va_p, device, clin))
        log.append({"epoch": ep, "train_loss": round(float(np.mean(losses)), 4), "val_macro_auc": round(val_auc, 4)})
        if val_auc > best:
            best, best_ep = val_auc, ep
            torch.save(model.state_dict(), out / f"seed{seed}.pt")
        print(f"  seed {seed} · epoch {ep:2d} | 학습 손실 {np.mean(losses):.4f} | 검증 macro AUC {val_auc:.3f}"
              f"{'  ← 최고' if ep == best_ep else ''}")
        if ep - best_ep >= args.patience:
            break
    pd.DataFrame(log).to_csv(out / f"log_seed{seed}.csv", index=False)
    return best, best_ep


def save_pred(model_fn, seeds, pids, y, bags, clin, device, path):
    pred = pd.DataFrame({"pid": pids, "y3": y})
    probs = []
    for s in seeds:
        P = predict(model_fn(s), bags, pids, device, clin)
        probs.append(P)
        for k in range(3):
            pred[f"p{k}_seed{s}"] = P[:, k]
    P = np.mean(probs, axis=0)
    for k in range(3):
        pred[f"p{k}_mean"] = P[:, k]
    pred.to_csv(path, index=False)
    return pred, probs, P


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patches", choices=["all", "tumor"], default="all")
    ap.add_argument("--encoder", default="hoptimus0")
    ap.add_argument("--clinical", choices=["none"] + sorted(FEATURES), default="clin5")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--patience", type=int, default=10)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--wd", type=float, default=1e-5)
    ap.add_argument("--max-patches", type=int, default=4096)
    ap.add_argument("--eval-test", action="store_true", help="학습은 하지 않고, 저장된 모델로 테스트 세트를 계산")
    args = ap.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    name = f"{args.patches}_{args.encoder}" + (f"_{args.clinical}" if args.clinical != "none" else "")
    out = OUT_DIR / "mil3" / name
    out.mkdir(parents=True, exist_ok=True)

    d = prepare(load_table())
    d["split"] = d["pid"].map(load_split())
    d["y3"] = to_3class(d["aln"])
    assert ((d["y3"] > 0).astype(int) == d["y"]).all(), "3구간 라벨과 N0/N+ 라벨이 맞지 않음"
    excl = train_excluded()
    d = d[~((d["split"] == "train") & d["pid"].isin(excl))]
    data = {s: (d.loc[d["split"] == s, "pid"].to_numpy(), d.loc[d["split"] == s, "y3"].to_numpy()) for s in ["train", "val", "test"]}
    clin, clin_dim = clinical_matrix(d, args.clinical) if args.clinical != "none" else (None, 0)
    print(f"장치: {device} | 버전: {name} | 학습에서 뺀 환자: {sorted(excl, key=int)}")
    for s, (p, y) in data.items():
        c = np.bincount(y, minlength=3)
        print(f"  {s}: {len(p)}명 → " + " · ".join(f"{CLASSES[k]} {c[k]}" for k in range(3)))

    need = data["test"][0] if args.eval_test else np.concatenate([data["train"][0], data["val"][0]])
    t0 = time.time()
    bags = load_bags(need, args.encoder, args.patches)
    print(f"특징 불러오기 {time.time() - t0:.0f}초")

    def load(s):
        m = make_model(bags, clin_dim, device)
        m.load_state_dict(torch.load(out / f"seed{s}.pt", map_location=device))
        return m

    if args.eval_test:
        te_p, te_y = data["test"]
        _, probs, P = save_pred(load, args.seeds, te_p, te_y, bags, clin, device, out / "test_pred.csv")
        for s, Ps in zip(args.seeds, probs):
            print(f"seed {s}: 테스트 macro AUC {macro_auc(te_y, Ps):.3f}")
        print(f"앙상블: 테스트 macro AUC {macro_auc(te_y, P):.3f} · 저장: {out / 'test_pred.csv'}")
        print("→ 이어서: python mil/bins.py --eval-test")
        return

    rows = []
    for s in args.seeds:
        best, ep = run_seed(s, data, bags, clin, clin_dim, args, device, out)
        rows.append({"seed": s, "best_epoch": ep, "val_macro_auc": round(best, 4)})
    va_p, va_y = data["val"]
    _, _, P = save_pred(load, args.seeds, va_p, va_y, bags, clin, device, out / "val_pred.csv")
    ens = macro_auc(va_y, P)
    rows.append({"seed": "앙상블", "best_epoch": "", "val_macro_auc": round(ens, 4)})
    res = pd.DataFrame(rows)
    res.to_csv(out / "result.csv", index=False)
    v = np.array([r["val_macro_auc"] for r in rows[:-1]])
    print("\n===== 결과 (검증 세트) =====")
    print(res.to_string(index=False))
    print(f"시드별 검증 macro AUC {v.mean():.3f} ± {v.std():.3f} | 앙상블 {ens:.3f} | 저장 위치: {out}")
    print("→ 이어서: python mil/bins.py   (검증 세트에서 이진 확률과 합치는 보정)")


if __name__ == "__main__":
    main()

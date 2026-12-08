"""attention MIL 학습: 생검 슬라이드 특징 → 림프절 전이(N0 vs N+)

버전 (--patches)
- all   : 조직 전체 패치 (기본, 주석이 필요 없음)
- tumor : 종양 표시(json) 안 패치만 (원저자 방식 재구현, outputs/annotated_v2의 in_tumor == 1)

임상 정보 결합 (--clinical)
- none  : 사진만 (기본)
- clin5 : + 나이 · 종양 크기 · ER · PR · HER2 (원저자 DL-CNB+C와 같은 5개)
- clin8 : + 조직형 · 조직 등급 · Ki-67 (결측 표시 포함)
  임상 정보는 임상 비교 모델과 같은 방식(숫자 표준화 · 결측 표시, 범주 원-핫)으로 바꾸되 학습 세트로만 맞춘다.
  작은 신경망을 거쳐 슬라이드 벡터 옆에 붙여 처음부터 함께 학습한다.

규칙 (모듈 2 공통, 2026-11-11 결정)
- 공식 분할: 학습 / 검증 / 테스트. 학습에서는 주석 영역에 볼 게 없는 6장(125 · 346 · 572 · 618 · 732 · 870)을
  두 버전 모두에서 뺀다 (annotated_v2/summary.csv의 status != ok 또는 n_tumor == 0, 모두 학습 세트에 있음)
- 설정 선택과 조기 종료는 검증 AUC로만. 테스트는 --eval-test를 줄 때만 계산한다 (마지막에 한 번)
- 시드를 여러 개 돌려 검증 AUC 평균 ± 표준편차를 보고, 예측은 시드 평균(앙상블)도 함께 저장

출력: outputs/mil/{patches}_{encoder}[_{clinical}]/
- seed{n}.pt                 : 검증 AUC가 가장 높았던 시점의 모델
- log_seed{n}.csv            : epoch별 학습 손실 · 검증 AUC
- val_pred.csv / test_pred.csv : 환자별 확률 (시드별 열 + 평균 열)
- result.csv                 : 시드별 · 앙상블 AUC

실행 예 (서버, GPU 1번)
  CUDA_VISIBLE_DEVICES=1 python mil/train_mil.py --patches all --seeds 0 --epochs 2      # 먼저 짧게 시험
  CUDA_VISIBLE_DEVICES=1 python mil/train_mil.py --patches all
  CUDA_VISIBLE_DEVICES=1 python mil/train_mil.py --patches tumor
  CUDA_VISIBLE_DEVICES=1 python mil/train_mil.py --patches all --clinical clin5
  CUDA_VISIBLE_DEVICES=1 python mil/train_mil.py --patches all --eval-test               # 마지막에 테스트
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
from baselines.baseline_clinical import load_table, prepare, load_split, auc_ci, FEATURES
from mil.abmil import GatedABMIL


def load_bags(pids, encoder, patches):
    """환자번호별 특징 묶음을 메모리에 올린다 (float16 그대로, 전체 약 2GB)"""
    import h5py
    fdir = OUT_DIR / f"features_{encoder}"
    adir = OUT_DIR / "annotated_v2"
    missing = [pid for pid in pids if not (fdir / f"{pid}.h5").exists()]
    if missing:
        raise SystemExit(f"특징 파일이 없는 환자 {len(missing)}명: {missing[:30]}{' ...' if len(missing) > 30 else ''}\n"
                         f"→ 특징 추출이 끝났는지 확인하세요 (wsi_pipeline/extract_features.py를 다시 실행하면 남은 것만 함)")
    bags = {}
    for pid in pids:
        with h5py.File(fdir / f"{pid}.h5", "r") as f:
            x = f["features"][:]
        if patches == "tumor":
            keep = pd.read_csv(adir / f"{pid}.csv")["in_tumor"].to_numpy().astype(bool)
            assert len(keep) == len(x), f"{pid}: 특징 {len(x)}개와 주석 표시 {len(keep)}개 수가 다름"
            x = x[keep]
        if len(x) == 0:
            raise SystemExit(f"{pid}: 쓸 패치가 0개입니다 (버전 {patches}). 학습 제외 규칙을 확인하세요")
        bags[pid] = x
    return bags


def clinical_matrix(d, which):
    """임상 정보 → 환자번호별 숫자 벡터. 변환 규칙은 학습 세트로만 맞춘다"""
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    f = FEATURES[which]
    pre = ColumnTransformer([
        ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()), f["num"]),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), f["cat"]),
    ])
    pre.fit(d.loc[d["split"] == "train", f["num"] + f["cat"]])
    X = pre.transform(d[f["num"] + f["cat"]]).astype(np.float32)
    return dict(zip(d["pid"], X)), X.shape[1]


def make_model(bags, clin_dim, device):
    return GatedABMIL(in_dim=next(iter(bags.values())).shape[1], clin_dim=clin_dim).to(device)


def train_excluded():
    s = pd.read_csv(OUT_DIR / "annotated_v2" / "summary.csv", dtype={"pid": str})
    return set(s.loc[(s["status"] != "ok") | (s["n_tumor"] == 0), "pid"])


@torch.no_grad()
def predict(model, bags, pids, device, clin=None):
    model.eval()
    out = []
    for pid in pids:
        x = torch.from_numpy(bags[pid]).float().to(device)
        c = torch.from_numpy(clin[pid]).to(device) if clin is not None else None
        logit, _, _ = model(x, c)
        out.append(torch.sigmoid(logit).item())
    return np.array(out)


def run_seed(seed, data, bags, clin, clin_dim, args, device, out):
    from sklearn.metrics import roc_auc_score
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tr_p, tr_y = data["train"]
    va_p, va_y = data["val"]
    model = make_model(bags, clin_dim, device)
    opt = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.wd)
    pos_weight = torch.tensor(float((tr_y == 0).sum() / max((tr_y == 1).sum(), 1)), dtype=torch.float32, device=device)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    best, best_ep, log = -1.0, -1, []
    for ep in range(1, args.epochs + 1):
        model.train()
        losses = []
        for i in rng.permutation(len(tr_p)):
            x = bags[tr_p[i]]
            if len(x) > args.max_patches:                 # 아주 큰 슬라이드는 매번 일부만 무작위로
                x = x[rng.choice(len(x), args.max_patches, replace=False)]
            x = torch.from_numpy(x).float().to(device)
            c = torch.from_numpy(clin[tr_p[i]]).to(device) if clin is not None else None
            logit, _, _ = model(x, c)
            loss = loss_fn(logit.unsqueeze(0), torch.tensor([float(tr_y[i])], device=device))
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(loss.item())
        val_auc = roc_auc_score(va_y, predict(model, bags, va_p, device, clin))
        log.append({"epoch": ep, "train_loss": round(float(np.mean(losses)), 4), "val_auc": round(val_auc, 4)})
        if val_auc > best:
            best, best_ep = val_auc, ep
            torch.save(model.state_dict(), out / f"seed{seed}.pt")
        print(f"  seed {seed} · epoch {ep:2d} | 학습 손실 {np.mean(losses):.4f} | 검증 AUC {val_auc:.3f}"
              f"{'  ← 최고' if ep == best_ep else ''}")
        if ep - best_ep >= args.patience:
            break
    pd.DataFrame(log).to_csv(out / f"log_seed{seed}.csv", index=False)
    return best, best_ep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patches", choices=["all", "tumor"], default="all")
    ap.add_argument("--encoder", default="hoptimus0")
    ap.add_argument("--clinical", choices=["none"] + sorted(FEATURES), default="none")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--patience", type=int, default=10, help="검증 AUC가 이만큼 epoch 동안 안 오르면 멈춤")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--wd", type=float, default=1e-5)
    ap.add_argument("--max-patches", type=int, default=4096)
    ap.add_argument("--eval-test", action="store_true", help="학습은 하지 않고, 저장된 모델로 테스트 세트를 계산")
    args = ap.parse_args()

    from sklearn.metrics import roc_auc_score
    device = "cuda" if torch.cuda.is_available() else "cpu"
    out = OUT_DIR / "mil" / (f"{args.patches}_{args.encoder}" + (f"_{args.clinical}" if args.clinical != "none" else ""))
    out.mkdir(parents=True, exist_ok=True)

    d = prepare(load_table())
    d["split"] = d["pid"].map(load_split())
    excl = train_excluded()
    d = d[~((d["split"] == "train") & d["pid"].isin(excl))]
    data = {s: (d.loc[d["split"] == s, "pid"].to_numpy(), d.loc[d["split"] == s, "y"].to_numpy()) for s in ["train", "val", "test"]}
    clin, clin_dim = clinical_matrix(d, args.clinical) if args.clinical != "none" else (None, 0)
    print(f"장치: {device} | 버전: {args.patches} | 임상 정보: {args.clinical} ({clin_dim}차원) | 학습에서 뺀 환자: {sorted(excl, key=int)}")
    print("환자 수 (N+): " + ", ".join(f"{s} {len(p)} ({int(y.sum())})" for s, (p, y) in data.items()))

    need = data["test"][0] if args.eval_test else np.concatenate([data["train"][0], data["val"][0]])
    t0 = time.time()
    bags = load_bags(need, args.encoder, args.patches)
    sizes = np.array([len(b) for b in bags.values()])
    print(f"특징 불러오기 {time.time() - t0:.0f}초 | 슬라이드당 패치 수 중앙값 {np.median(sizes):.0f}, 최소 {sizes.min()}, 최대 {sizes.max()}")

    if args.eval_test:
        te_p, te_y = data["test"]
        pred = pd.DataFrame({"pid": te_p, "y": te_y})
        for s in args.seeds:
            model = make_model(bags, clin_dim, device)
            model.load_state_dict(torch.load(out / f"seed{s}.pt", map_location=device))
            pred[f"p_seed{s}"] = predict(model, bags, te_p, device, clin)
        pred["p_mean"] = pred[[f"p_seed{s}" for s in args.seeds]].mean(axis=1)
        pred.to_csv(out / "test_pred.csv", index=False)
        for s in args.seeds:
            print(f"seed {s}: 테스트 AUC {roc_auc_score(te_y, pred[f'p_seed{s}']):.3f}")
        a, lo, hi = auc_ci(te_y, pred["p_mean"].to_numpy())
        print(f"앙상블(시드 평균): 테스트 AUC {a:.3f} ({lo:.3f}–{hi:.3f}) · 저장: {out / 'test_pred.csv'}")
        return

    rows = []
    for s in args.seeds:
        best, ep = run_seed(s, data, bags, clin, clin_dim, args, device, out)
        rows.append({"seed": s, "best_epoch": ep, "val_auc": round(best, 4)})

    va_p, va_y = data["val"]
    pred = pd.DataFrame({"pid": va_p, "y": va_y})
    for s in args.seeds:
        model = make_model(bags, clin_dim, device)
        model.load_state_dict(torch.load(out / f"seed{s}.pt", map_location=device))
        pred[f"p_seed{s}"] = predict(model, bags, va_p, device, clin)
    pred["p_mean"] = pred[[f"p_seed{s}" for s in args.seeds]].mean(axis=1)
    pred.to_csv(out / "val_pred.csv", index=False)
    ens = roc_auc_score(va_y, pred["p_mean"])
    rows.append({"seed": "앙상블", "best_epoch": "", "val_auc": round(ens, 4)})
    res = pd.DataFrame(rows)
    res.to_csv(out / "result.csv", index=False)

    v = np.array([r["val_auc"] for r in rows[:-1]])
    print("\n===== 결과 (검증 세트) =====")
    print(res.to_string(index=False))
    print(f"시드별 검증 AUC {v.mean():.3f} ± {v.std():.3f} | 앙상블 {ens:.3f}")
    print(f"참고: 원저자 검증 AUC DL-CNB 0.808 · DL-CNB+C 0.823 · 임상 비교 모델(clin5) 0.708 | 저장 위치: {out}")


if __name__ == "__main__":
    main()

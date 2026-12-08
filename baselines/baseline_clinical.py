"""임상 비교 모델: 임상 정보만으로 림프절 전이(N0 vs N+) 예측 — 로지스틱 회귀

두 가지를 같은 방법으로 만든다
- clin5 : 나이, 종양 크기, ER, PR, HER2 (원저자 DL-CNB와 같은 5개, 원저자 테스트 AUC 0.613)
- clin8 : clin5 + 조직형, 조직 등급(+ 결측 표시), Ki-67(+ 결측 표시)

규칙 (모듈 2 공통)
- 공식 분할 그대로: 학습 630 / 검증 210 / 테스트 218
- 설정(정규화 세기 C)과 임계값은 검증 세트에서만 고른다. 테스트는 마지막에 한 번 계산
- 임계값: 검증 세트에서 민감도 90% 이상이 되는 가장 높은 값 → 테스트에서 그대로 민감도 · 특이도 · NPV 계산

출력
- outputs/baseline_clinical/result.csv       : 모델별 검증 · 테스트 AUC(95% CI), 임계값, 테스트 민감도 · 특이도 · NPV
- outputs/baseline_clinical/predictions.csv  : 환자별 예측 확률 (나중에 사진 모델과 비교 · 결합할 때 씀)

실행 예
  python baselines/baseline_clinical.py --inspect   # 엑셀 열 이름과 값부터 확인
  python baselines/baseline_clinical.py
"""
import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # 저장소 루트를 import 경로에 추가
from config import CLINICAL_XLSX, SPLIT_DIR, OUT_DIR

OUT = OUT_DIR / "baseline_clinical"
TARGET_SENS = 0.90
# 엑셀 열 이름 → 코드에서 쓰는 이름 (공백 · 괄호 · 대소문자를 무시하고 맞춘다)
COLS = {"patientid": "pid", "ageyears": "age", "tumoursizecm": "size", "tumourtype": "type",
        "histologicalgrading": "grade", "er": "er", "pr": "pr", "her2": "her2", "ki67": "ki67",
        "alnstatus": "aln"}
FEATURES = {
    "clin5": {"num": ["age", "size"], "cat": ["er", "pr", "her2"]},
    "clin8": {"num": ["age", "size", "ki67"], "cat": ["er", "pr", "her2", "type", "grade"]},
}


def key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def load_table():
    raw = pd.read_excel(CLINICAL_XLSX)
    found = {c: COLS[key(c)] for c in raw.columns if key(c) in COLS}
    missing = sorted(set(COLS.values()) - set(found.values()))
    if missing:
        sys.exit(f"엑셀에서 찾지 못한 열: {missing}\n엑셀 열 이름: {list(raw.columns)}\n→ COLS를 엑셀 이름에 맞게 고치세요")
    df = raw.rename(columns=found)[list(COLS.values())].copy()
    df["pid"] = df["pid"].astype(str).str.strip()
    return df


def parse_ki67(v):
    """0.30, '30%', '30-40%', '＞50%', '＜5%' → 0–1 사이 숫자. 읽을 수 없으면 NaN"""
    if pd.isna(v):
        return np.nan
    if isinstance(v, (int, float)):
        x = float(v)
        return x / 100 if x > 1 else x
    raw = str(v).strip()
    pct = "%" in raw   # '%'가 붙어 있으면 항상 퍼센트 ('1%' → 0.01)
    s = raw.replace("＞", ">").replace("＜", "<").replace("%", "").replace(" ", "")
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", s)]
    if not nums:
        return np.nan
    if "-" in s and len(nums) == 2:
        x = sum(nums) / 2
    elif s.startswith(">"):
        x = nums[0] + 5          # '＞50%' → 55% (범위 바깥쪽으로 조금)
    elif s.startswith("<"):
        x = nums[0] / 2          # '＜5%' → 2.5%
    else:
        x = nums[0]
    return x / 100 if (pct or x > 1) else x


def prepare(df):
    d = df.copy()
    d["y"] = (d["aln"].astype(str).str.strip().str.upper() != "N0").astype(int)
    d["ki67"] = d["ki67"].map(parse_ki67)
    for c in ["age", "size"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    for c in ["er", "pr", "her2", "type", "grade"]:
        d[c] = d[c].astype(str).str.strip().replace({"nan": "missing", "": "missing", "None": "missing"})
    return d


def load_split():
    sp = {}
    for name in ["train", "val", "test"]:
        for pid in (SPLIT_DIR / f"{name}_id.txt").read_text().split():
            sp[pid.strip()] = name
    return sp


def build_model(num, cat, C):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    pre = ColumnTransformer([
        ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()), num),
        ("cat", OneHotEncoder(handle_unknown="ignore"), cat),
    ])
    return make_pipeline(pre, LogisticRegression(C=C, max_iter=5000, class_weight="balanced"))


def threshold_for_sensitivity(y, p, target):
    """민감도가 target 이상이 되는 가장 높은 임계값"""
    pos = np.sort(p[y == 1])[::-1]
    k = int(np.ceil(target * len(pos)))
    return float(pos[k - 1])


def metrics_at(y, p, t):
    pred = p >= t
    tp, fn = int((pred & (y == 1)).sum()), int((~pred & (y == 1)).sum())
    tn, fp = int((~pred & (y == 0)).sum()), int((pred & (y == 0)).sum())
    return {"sens": tp / max(tp + fn, 1), "spec": tn / max(tn + fp, 1), "npv": tn / max(tn + fn, 1)}


def auc_ci(y, p, n_boot=1000, seed=0):
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() != y[i].max():
            vals.append(roc_auc_score(y[i], p[i]))
    return roc_auc_score(y, p), np.percentile(vals, 2.5), np.percentile(vals, 97.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect", action="store_true", help="엑셀 열 이름과 값 분포만 출력")
    args = ap.parse_args()

    df = load_table()
    if args.inspect:
        print("환자 수:", len(df))
        for c in ["aln", "er", "pr", "her2", "type", "grade"]:
            print(f"\n[{c}]\n{df[c].value_counts(dropna=False).to_string()}")
        print("\n[ki67 예시]", df["ki67"].dropna().astype(str).unique()[:20].tolist())
        print("\n[ki67 읽기 실패]", df.loc[df["ki67"].map(parse_ki67).isna(), "ki67"].tolist()[:20])
        return

    from sklearn.metrics import roc_auc_score
    d = prepare(df)
    d["split"] = d["pid"].map(load_split())
    if d["split"].isna().any():
        print("분할 목록에 없는 환자:", d.loc[d["split"].isna(), "pid"].tolist()[:20])
    print(d.groupby("split")["y"].agg(["count", "sum"]).rename(columns={"count": "환자", "sum": "N+"}).to_string())

    tr, va, te = (d[d["split"] == s] for s in ["train", "val", "test"])
    rows, preds = [], d[["pid", "split", "y"]].copy()
    for name, f in FEATURES.items():
        cols = f["num"] + f["cat"]
        best = max(((C, roc_auc_score(va["y"], build_model(f["num"], f["cat"], C).fit(tr[cols], tr["y"])
                                      .predict_proba(va[cols])[:, 1])) for C in [0.01, 0.1, 1, 10]),
                   key=lambda t: t[1])
        model = build_model(f["num"], f["cat"], best[0]).fit(tr[cols], tr["y"])
        pv, pt = model.predict_proba(va[cols])[:, 1], model.predict_proba(te[cols])[:, 1]
        t = threshold_for_sensitivity(va["y"].to_numpy(), pv, TARGET_SENS)
        a, lo, hi = auc_ci(te["y"].to_numpy(), pt)
        m = metrics_at(te["y"].to_numpy(), pt, t)
        rows.append({"model": name, "C": best[0], "val_auc": round(best[1], 3), "test_auc": round(a, 3),
                     "test_auc_ci": f"{lo:.3f}–{hi:.3f}", "threshold": round(t, 3),
                     "test_sens": round(m["sens"], 3), "test_spec": round(m["spec"], 3), "test_npv": round(m["npv"], 3)})
        preds[f"p_{name}"] = model.predict_proba(d[cols])[:, 1]

    OUT.mkdir(parents=True, exist_ok=True)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "result.csv", index=False)
    preds.to_csv(OUT / "predictions.csv", index=False)
    print("\n" + res.to_string(index=False))
    print(f"\n참고: 원저자 임상만 테스트 AUC 0.613 (0.545–0.678) · 저장 위치: {OUT}")


if __name__ == "__main__":
    main()

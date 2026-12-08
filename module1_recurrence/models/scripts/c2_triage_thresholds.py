"""③ Oncotype 앞 선별: 저위험 기준값별 검사 절감 vs Oncotype 고위험 놓침 (검사 권고 환자만).

Oncotype 고위험 = 유사 RS 상위 17% (pseudo_rs.py, RS ≥ 26 상당). 우리 저위험 = conditional 재보정 확률 < 기준값.
기준값마다: 저위험 비율(검사 절감) · 놓침(유사 RS 고위험 중 저위험으로 간 비율) · 저위험군 안 유사 RS 고위험 비율 · 저위험군 10년 원격 재발률.
놓침 목표(10 · 5 · 3%)별로 지킬 수 있는 최대 절감도 점수 순위로 구해, 검사 전에 쓸 수 있는 CTS5 · 측정 RNA 점수(상한)와 비교한다.
AUC = 점수로 유사 RS 고위험을 가려내는 능력 (기준값과 무관한 요약).
- SCAN-B 검사 권고 확인 반: H&E 점수는 시뮬레이션 (c2_use_eval과 같음). 점추정은 N_SIM번 평균, 95% CI는 잡음 + 환자 부트스트랩 N_BOOT번.
- TCGA 검사 권고: 실제 H&E 점수 (기관 단위 교차검증), 95% CI는 환자 부트스트랩.
실행: python -m module1_recurrence.models.scripts.c2_triage_thresholds
결과: outputs/module1/c2_triage_thresholds.json
"""
import json

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from module1_recurrence.data.scripts.external_fetch import DATA
from module1_recurrence.models.scripts.c2_combined import cts5
from module1_recurrence.models.scripts.c2_he_calibration import GH_W, GH_X, km10, scanb_recalibration
from module1_recurrence.models.scripts.c2_use_eval import VERSIONS, relation

OUT = DATA.parent / "outputs" / "module1" / "c2_triage_thresholds.json"
CUTS = [0.02, 0.025, 0.03, 0.035, 0.04, 0.045, 0.05, 0.06, 0.07]
MISS_TARGETS = [0.10, 0.05, 0.03]
N_SIM = 20
N_BOOT = 300


def at_cut(low, rs_high, t, e):
    return {"low_share_%": 100 * low.mean(), "miss_%": 100 * low[rs_high].mean(),
            "rs_high_in_low_%": 100 * rs_high[low].mean() if low.any() else np.nan,
            "dr10y_low_%": km10(t[low], e[low]) if low.sum() >= 5 else np.nan}


def max_spare(score, rs_high, target):
    """점수 낮은 순으로 저위험에 넣을 때, 놓침 ≤ target을 지키는 최대 저위험 비율(%)."""
    order = np.argsort(score)
    miss = np.cumsum(rs_high[order]) / rs_high.sum()
    ok = np.flatnonzero(miss <= target)
    return 100 * (ok.max() + 1) / len(score) if len(ok) else 0.0


def summarize(point, boots):
    """point: 점추정 dict 목록(평균), boots: 부트스트랩 dict 목록 → {키: [값, 하한, 상한]}."""
    out = {}
    for k in point[0]:
        p = np.nanmean([d[k] for d in point])
        b = np.array([d[k] for d in boots], dtype=float)
        lo, hi = np.nanpercentile(b, [2.5, 97.5]) if np.isfinite(b).any() else (np.nan, np.nan)
        out[k] = [round(float(x), 3 if k == "auc" else 1) for x in (p, lo, hi)]
    return out


def evaluate(score, prob, rs_high, t, e):
    """score: 순위 점수, prob: 확률(없으면 None)."""
    d = {"auc": roc_auc_score(rs_high, score)}
    for m in MISS_TARGETS:
        d[f"max_spare_at_miss_le_{int(m * 100)}%"] = max_spare(score, rs_high, m)
    if prob is not None:
        for c in CUTS:
            for k, v in at_cut(prob < c, rs_high, t, e).items():
                d[f"cut_{c * 100:g}%_{k}"] = v
    return d


def main():
    rng = np.random.default_rng(0)
    beta, s0, mean, val = scanb_recalibration()

    def cond_prob(h, rel):
        x = (rel["a"] + rel["b"] * np.asarray(h))[:, None] + rel["sigma"] * GH_X[None, :]
        return 1 - (GH_W[None, :] / GH_W.sum() * s0 ** np.exp(beta * (x - mean))).sum(1)

    rs = pd.read_csv(DATA / "scanb" / "pseudo_rs.csv", index_col="patient_id")
    v = val.join(rs[["pseudo_rs", "rs_group"]], how="inner")
    v["cts5"] = cts5(v.tumor_size_mm, v.nodes.map({"N0": 0, "SubMicroMet": 0, "1to3": 1.5, "4toX": 3}), v.grade, v.age_range)
    v = v.dropna(subset=["cts5"])
    t, e, rh, rna = v["T"].to_numpy(), v.E.to_numpy(), (v.rs_group == "high").to_numpy(), v.c2_raw.to_numpy()
    n = len(v)
    res = {"scanb_validation_half": {"n": n, "events_10y": int(e.sum()), "rs_high_n": int(rh.sum())},
           "tcga_recommended": {}}
    S = res["scanb_validation_half"]
    rna_prob = lambda x: 1 - s0 ** np.exp(beta * (np.asarray(x) - mean))  # noqa: E731
    boot_idx = [rng.integers(0, n, n) for _ in range(N_BOOT)]
    S["rna_score (r = 1)"] = summarize([evaluate(rna, rna_prob(rna), rh, t, e)],
                                       [evaluate(rna[i], rna_prob(rna[i]), rh[i], t[i], e[i]) for i in boot_idx])
    c5 = v.cts5.to_numpy()
    S["cts5"] = summarize([evaluate(c5, None, rh, t, e)], [evaluate(c5[i], None, rh[i], t[i], e[i]) for i in boot_idx])
    rels = {}
    for name, f in VERSIONS.items():
        rel, s = relation(DATA / "hsi" / f)
        rels[name] = (rel, s)
        sim = lambda: rel["c"] + rel["d"] * rna + rng.normal(0, rel["noise"], n)  # noqa: E731
        point = []
        for _ in range(N_SIM):
            h = sim()
            point.append(evaluate(h, cond_prob(h, rel), rh, t, e))
        boots = []
        for i in boot_idx:
            h = sim()[i]
            boots.append(evaluate(h, cond_prob(h, rel), rh[i], t[i], e[i]))
        S[f"he_{name} (r = {rel['r']:.3f})"] = summarize(point, boots)
        print("SCAN-B", name, flush=True)

    trs = pd.read_csv(DATA / "tcga" / "pseudo_rs.csv", index_col="patient_id")
    from module1_recurrence.models.scripts.c2_combined import tcga_cts5
    for name, (rel, s) in rels.items():
        tc = s[s.cohort == "TCGA HR+/HER2- (CV)"].join(trs[["rs_group"]], how="inner").join(tcga_cts5())
        tc = tc[tc.recommended.astype(bool)]
        h, q = tc.score.to_numpy(), cond_prob(tc.score, rel)
        tt, ee, rr = tc.time.to_numpy(), tc.event.astype(int).to_numpy(), (tc.rs_group == "high").to_numpy()
        idx = [i for i in (rng.integers(0, len(tc), len(tc)) for _ in range(N_BOOT)) if rr[i].any() and (~rr[i]).any()]
        T = res["tcga_recommended"]
        T["n"], T["events_10y"], T["rs_high_n"] = len(tc), int(ee.sum()), int(rr.sum())
        T[f"he_{name}"] = summarize([evaluate(h, q, rr, tt, ee)], [evaluate(h[i], q[i], rr[i], tt[i], ee[i]) for i in idx])
        c5 = tc.cts5.to_numpy()
        T["cts5"] = summarize([evaluate(c5, None, rr, tt, ee)], [evaluate(c5[i], None, rr[i], tt[i], ee[i]) for i in idx])
    OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

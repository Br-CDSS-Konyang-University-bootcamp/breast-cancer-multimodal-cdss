"""H&E 재발 점수가 어떤 쓰임에 맞는지 세 가지 지표로 평가한다 (Oncotype 기준, 검사 권고 환자만).

① 단독 예측: 10년 원격 재발 C-index.
② Oncotype 뒤 보완: Oncotype 저위험(유사 RS가 high가 아님, RS ≤ 25 상당) 안에서 우리 고위험(≥ 10%)과 나머지의 10년 원격 재발률,
   그 안의 원격 재발 중 우리 고위험이 잡은 비율.
③ Oncotype 앞 선별: 우리 저위험(< 5%) 비율(검사를 줄일 수 있는 비율), 그 안의 유사 RS 고위험 비율 · 10년 원격 재발률,
   유사 RS 고위험 환자 중 우리 저위험으로 빠지는 비율(놓침).
Oncotype 점수: 실제 RS가 공개 데이터에 없어 유사 RS(pseudo_rs.py, Oncotype 21개 유전자 공식, 순위로 하위 16% low · 상위 17% high)를 씀.
우리 위험 구간: H&E 점수 → conditional 재보정 확률 (c2_he_calibration과 같은 식) → < 5% / 5–10% / ≥ 10%.
데이터
- SCAN-B 검사 권고 확인 반 (재보정에 쓰지 않은 절반): H&E 점수는 TCGA에서 잰 H&E | RNA 관계로 만든 시뮬레이션 (N_SIM번 평균).
  측정 RNA 점수 자체(H&E가 RNA를 완벽히 재현할 때)와 CTS5(발표 기준 3.13 · 3.86)도 같은 지표로 비교.
- TCGA 검사 권고: 실제 H&E 점수 (기관 단위 교차검증). 원격 재발 12건이라 ①②는 참고, ③의 유사 RS 일치는 사건 수와 무관.
H&E 점수는 두 버전: hr_only (HR+/HER2−만 학습, data/hsi/c2_validation_scores_hr_only_20261117.csv) ·
plus_other (다른 아형 추가, data/hsi/c2_validation_scores.csv).
실행: python -m module1_recurrence.models.scripts.c2_use_eval
결과: outputs/module1/c2_use_eval.json
"""
import json

import numpy as np
import pandas as pd
from lifelines.utils import concordance_index

from module1_recurrence.data.scripts.external_fetch import DATA
from module1_recurrence.models.scripts.c2_combined import cts5
from module1_recurrence.models.scripts.c2_he_calibration import GH_W, GH_X, km10, scanb_recalibration

OUT = DATA.parent / "outputs" / "module1" / "c2_use_eval.json"
N_SIM = 20
LOW, HIGH = 0.05, 0.10
CTS5_CUTS = (3.13, 3.86)
VERSIONS = {"hr_only": "c2_validation_scores_hr_only_20261117.csv", "plus_other": "c2_validation_scores.csv"}


def metrics(t, e, score, low, high, rs_high):
    """score: 순위용 점수, low/high: 우리 저 · 고위험 bool, rs_high: 유사 RS 고위험 bool."""
    rs_ok = ~rs_high
    caught = e[rs_ok & high].sum() / max(e[rs_ok].sum(), 1)
    return {
        "1_c_index": concordance_index(t, -score, e),
        "2_rs_not_high_n": int(rs_ok.sum()), "2_rs_not_high_events": int(e[rs_ok].sum()),
        "2_our_high_share_%": 100 * high[rs_ok].mean(),
        "2_dr10y_our_high_%": km10(t[rs_ok & high], e[rs_ok & high]),
        "2_dr10y_our_rest_%": km10(t[rs_ok & ~high], e[rs_ok & ~high]),
        "2_events_caught_by_our_high_%": 100 * caught,
        "3_our_low_share_%": 100 * low.mean(),
        "3_rs_high_within_our_low_%": 100 * rs_high[low].mean() if low.any() else None,
        "3_rs_high_sent_to_our_low_%": 100 * low[rs_high].mean(),
        "3_dr10y_our_low_%": km10(t[low], e[low]),
        "3_events_in_our_low": int(e[low].sum()),
    }


def mean_dicts(ds):
    out = {}
    for k in ds[0]:
        v = [d[k] for d in ds]
        out[k] = None if any(x is None for x in v) else round(float(np.mean(v)), 3 if k == "1_c_index" else 1)
    return out


def relation(path):
    """TCGA에서 잰 RNA | H&E (a, b, σ)와 H&E | RNA (c, d, 잡음)."""
    s = pd.read_csv(path, index_col="id", dtype={"id": str})
    tc = s[s.cohort == "TCGA HR+/HER2- (CV)"]
    he, rna = tc.score.to_numpy(), tc.measured.to_numpy()
    b, a = np.polyfit(he, rna, 1)
    d, c = np.polyfit(rna, he, 1)
    return dict(a=a, b=b, sigma=np.std(rna - (a + b * he), ddof=2), c=c, d=d, noise=np.std(he - (c + d * rna), ddof=2),
                r=float(np.corrcoef(he, rna)[0, 1])), s


def main():
    rng = np.random.default_rng(0)
    beta, s0, mean, val = scanb_recalibration()
    rna_prob = lambda x: 1 - s0 ** np.exp(beta * (np.asarray(x) - mean))  # noqa: E731

    def cond_prob(h, rel):
        x = (rel["a"] + rel["b"] * np.asarray(h))[:, None] + rel["sigma"] * GH_X[None, :]
        return 1 - (GH_W[None, :] / GH_W.sum() * s0 ** np.exp(beta * (x - mean))).sum(1)

    # SCAN-B 확인 반
    rs = pd.read_csv(DATA / "scanb" / "pseudo_rs.csv", index_col="patient_id")
    v = val.join(rs[["pseudo_rs", "rs_group"]], how="inner")  # val은 cohort.csv 열(크기 · 등급 · 림프절 · 나이)을 이미 가짐
    v["cts5"] = cts5(v.tumor_size_mm, v.nodes.map({"N0": 0, "SubMicroMet": 0, "1to3": 1.5, "4toX": 3}), v.grade, v.age_range)
    v = v.dropna(subset=["cts5"])
    t, e, rs_high = v["T"].to_numpy(), v.E.to_numpy(), (v.rs_group == "high").to_numpy()
    res = {"scanb_validation_half": {"n": len(v), "events_10y": int(e.sum()), "observed_10y_%": km10(t, e),
                                     "pseudo_rs_groups_dr10y_%": {g: km10(t[v.rs_group == g], e[v.rs_group == g])
                                                                  for g in ["low", "intermediate", "high"]}}}
    S = res["scanb_validation_half"]
    p = rna_prob(v.c2_raw)
    S["rna_score (r = 1)"] = mean_dicts([metrics(t, e, v.c2_raw.to_numpy(), p < LOW, p >= HIGH, rs_high)])
    S["cts5"] = mean_dicts([metrics(t, e, v.cts5.to_numpy(), (v.cts5 < CTS5_CUTS[0]).to_numpy(),
                                    (v.cts5 >= CTS5_CUTS[1]).to_numpy(), rs_high)])
    S["pseudo_rs_c_index"] = round(concordance_index(t, -v.pseudo_rs, e), 3)
    rels = {}
    for name, f in VERSIONS.items():
        rel, s = relation(DATA / "hsi" / f)
        rels[name] = (rel, s)
        runs = []
        for _ in range(N_SIM):
            h = rel["c"] + rel["d"] * v.c2_raw.to_numpy() + rng.normal(0, rel["noise"], len(v))
            q = cond_prob(h, rel)
            runs.append(metrics(t, e, h, q < LOW, q >= HIGH, rs_high))
        S[f"he_{name} (r = {rel['r']:.3f})"] = mean_dicts(runs)

    # TCGA 검사 권고 (실제 H&E)
    trs = pd.read_csv(DATA / "tcga" / "pseudo_rs.csv", index_col="patient_id")
    res["tcga_recommended"] = {}
    for name, (rel, s) in rels.items():
        tc = s[s.cohort == "TCGA HR+/HER2- (CV)"].join(trs[["pseudo_rs", "rs_group"]], how="inner")
        tc = tc[tc.recommended.astype(bool)]
        q = cond_prob(tc.score, rel)
        tt, ee, rh = tc.time.to_numpy(), tc.event.astype(int).to_numpy(), (tc.rs_group == "high").to_numpy()
        res["tcga_recommended"]["n"], res["tcga_recommended"]["events"] = len(tc), int(ee.sum())
        res["tcga_recommended"]["pseudo_rs_c_index"] = round(concordance_index(tt, -tc.pseudo_rs, ee), 3)
        res["tcga_recommended"][f"he_{name}"] = mean_dicts([metrics(tt, ee, tc.score.to_numpy(), q < LOW, q >= HIGH, rh)])
    OUT.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

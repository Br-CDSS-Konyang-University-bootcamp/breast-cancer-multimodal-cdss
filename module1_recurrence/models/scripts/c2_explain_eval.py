"""환자별 설명 검증: H&E로 예측한 유전자 묶음 기여가 실제 조직 · 병리 소견과 맞는지 본다.

입력: 서버 c2_he_explain의 data/hsi/c2_explain_scores.csv (묶음별 H&E 예측, TCGA는 측정 RNA 기여도).
기여 = Σ 가중치 × 발현(z), 위험 방향 (+ = 위험을 올림). 에스트로겐 유전자는 대부분 가중치가 음수라 ER이 높을수록 기여가 낮아야 맞다.
검증
- TCGA HR+/HER2− (교차검증 예측): ① 측정 RNA 기여와의 r ② 병리 판독(Thennavan 2021)과 Spearman:
  증식 ↔ 유사분열 · 핵 다형성 점수, 에스트로겐 ↔ ER · PR 양성 비율(임상 파일, 구간 중앙값), 면역 ↔ 염증 유무(AUC),
  기질 ↔ 상피 면적(적을수록 기질 많음). 같은 지표를 측정 RNA 기여로도 계산해 상한으로 둠.
- HistologyHSI-BC 47명 (외부, TCGA 전체 모델): 증식 ↔ Ki67 높음/낮음(AUC) · 등급(Spearman), 에스트로겐 ↔ ER · PR 양성(AUC).
환자별 설명: 묶음 기여를 TCGA 평균 환자 대비 차이(표준편차 단위)로 바꾸고, 묶음별 신뢰도(교차검증 r)를 함께 붙인다.
실행: python -m module1_recurrence.models.scripts.c2_explain_eval
결과: outputs/module1/c2_explain_eval.json, outputs/module1/c2_explain_hsi.csv (HistologyHSI-BC 환자별 설명)
"""
import json

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

from module1_recurrence.data.scripts.external_fetch import DATA
from module1_recurrence.data.scripts.gdc_fetch import RAW

OUT = DATA.parent / "outputs" / "module1"
MODULES = ["proliferation", "estrogen", "stroma", "immune", "other"]
RELIABLE_R = 0.5


def score_of(s):
    """'(score = 2) ...' → 2."""
    return pd.to_numeric(s.astype(str).str.extract(r"score = (\d)")[0], errors="coerce")


def pct_mid(s):
    """'90-99%' → 94.5, '<10%' → 5."""
    s = s.astype(str)
    lo_hi = s.str.extract(r"(\d+)-(\d+)%").astype(float)
    return lo_hi.mean(axis=1).where(~s.str.startswith("<10"), 5.0)


def rho(x, y):
    m = x.notna() & y.notna()
    r, p = spearmanr(x[m], y[m])
    return {"spearman": round(float(r), 3), "p": float(f"{p:.2g}"), "n": int(m.sum())}


def auc(score, label):
    m = score.notna() & label.notna()
    return {"auc": round(float(roc_auc_score(label[m].astype(int), score[m])), 3), "n": int(m.sum()), "positive": int(label[m].sum())}


def main():
    s = pd.read_csv(DATA / "hsi" / "c2_explain_scores.csv", index_col="id", dtype={"id": str})
    tc = s[s.cohort == "TCGA HR+/HER2- (CV)"]
    hs = s[s.cohort == "HistologyHSI-BC"]
    res = {"tcga_cv_r_with_measured": {m: round(float(np.corrcoef(tc[f"pred_{m}"], tc[f"measured_{m}"])[0, 1]), 3)
                                       for m in [*MODULES, "total"]}}
    mu, sd = tc[[f"pred_{m}" for m in MODULES]].mean(), tc.pred_total.std()
    tot = tc[[f"measured_{m}" for m in MODULES]].var().sum()
    res["tcga_measured_variance_share_%"] = {m: round(float(100 * tc[f"measured_{m}"].var() / tot), 1) for m in MODULES}

    # TCGA 병리 판독
    th = pd.read_excel(RAW / "thennavan2021_mmc3.xlsx")
    th.index = th["Sample CLID"].astype(str).str[:12]
    th = th[~th.index.duplicated()]
    cl = pd.read_csv(RAW / "nationwidechildrens.org_clinical_patient_brca.txt", sep="\t", skiprows=[1, 2]).set_index("bcr_patient_barcode")
    p = pd.DataFrame({"mitosis": score_of(th.Mitosis), "pleomorphism": score_of(th["Nuclear pleomorphism"]),
                      "inflammation": th.Inflammation.map({"Present": 1, "Absent": 0}),
                      "epithelial_area": th["Epithelial area"].astype(str).str.strip().map(
                          {"<25% (Low)": 1, "25-75% (Moderate)": 2, ">75% (High)": 3})}).reindex(tc.index)
    p["er_pct"] = pct_mid(cl.er_status_ihc_Percent_Positive).reindex(tc.index)
    p["pr_pct"] = pct_mid(cl.pr_status_ihc_percent_positive).reindex(tc.index)
    checks = [("proliferation", "mitosis", rho), ("proliferation", "pleomorphism", rho), ("estrogen", "er_pct", rho),
              ("estrogen", "pr_pct", rho), ("immune", "inflammation", auc), ("stroma", "epithelial_area", rho)]
    res["tcga_pathology"] = {f"{m} vs {k}": {"H&E": f(tc[f"pred_{m}"], p[k]), "RNA (ceiling)": f(tc[f"measured_{m}"], p[k])}
                             for m, k, f in checks}

    # HistologyHSI-BC 임상
    cl2 = pd.read_excel(DATA / "hsi" / "clinical.xlsx", sheet_name="Clinical Data")
    cl2.index = cl2["Case ID"].astype(str)
    h = hs.join(cl2, how="inner")
    res["hsi"] = {"proliferation vs Ki67 high": auc(h.pred_proliferation, h.KI67),
                  "proliferation vs grade": rho(h.pred_proliferation, h.Tumor_histologic_grade),
                  "total vs Ki67 high": auc(h.pred_total, h.KI67),
                  "estrogen vs ER positive (low contribution expected)": auc(-h.pred_estrogen, h.ER),
                  "estrogen vs PR positive (low contribution expected)": auc(-h.pred_estrogen, h.PR)}

    # 환자별 설명 (HistologyHSI-BC): 평균 환자 대비 차이, 총점 표준편차 단위
    rel = res["tcga_cv_r_with_measured"]
    ex = pd.DataFrame({m: (h[f"pred_{m}"] - mu[f"pred_{m}"]) / sd for m in MODULES}).round(2)
    ex["total"] = ((h.pred_total - tc.pred_total.mean()) / sd).round(2)
    ex["main_driver"] = ex[MODULES].abs().idxmax(axis=1)
    ex = ex.join(h[["Relapse", "KI67", "Tumor_histologic_grade", "ER", "PR"]])
    ex.to_csv(OUT / "c2_explain_hsi.csv")
    res["module_reliability"] = {m: ("reliable" if rel[m] >= RELIABLE_R else "low") for m in MODULES}
    res["hsi_main_driver_counts"] = ex.main_driver.value_counts().to_dict()
    (OUT / "c2_explain_eval.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps(res, indent=2, ensure_ascii=False))
    print(ex.sort_values("total").iloc[[0, 1, len(ex) // 2, -2, -1]].to_string())


if __name__ == "__main__":
    main()

"""환자 리포트 한 번에 만들기 (서버, GPU): H&E 슬라이드 + 임상 정보 → 10년 원격 재발 확률 + 유전자 type 설명 그림.

순서: 조직 타일 고르기(thumb_tiles, 128 µm 격자) → H-optimus-0 특징(extract) → 슬라이드 평균 벡터
→ 재발 점수 · 유전자 272개 예측 (c2_report_fit 모델) → 10년 원격 재발 확률 (c2_report_params 고정값) → 그림 (c2_report_figure).
특징 파일(.h5)이 이미 있으면 --features로 주어 앞 두 단계를 건너뛴다. 작업 파일은 --work(기본: 결과 옆 {이름}_work)에 남아 다시 돌리면 재사용한다.
임상 정보는 화면의 환자 줄과 ① 실행 조건(HR+/HER2−, Oncotype 검사 권고 = N0 & 종양 > 5 mm 또는 폐경 후 림프절 1–3개)에만 쓰고,
확률 계산에는 쓰지 않는다.
실행 (서버, ~/team_project_final에서):
  python -m module1_recurrence.models.scripts.c2_report --slide data/sj/hsi/01_01_Histological_Images/229.mrxs \\
      --models data/sj/c2_report/models.joblib --out ~/scratch_c2/report_229.png \\
      --id 229 --age 83 --menopause post --size_mm 35 --grade 3 --nodes 8/12 --er pos --pr pos --her2 neg
결과: {out}.png (그림), {out}.json (점수 · 확률 · type별 기여)
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from module1_recurrence.models.scripts.c2_report_figure import draw
from module1_recurrence.models.scripts.c2_report_params import load, probability


def slide_mean(slide, work, device=None, fp32=False, batch_size=128, workers=8):
    """슬라이드 → (조직 타일 특징 평균 1536차원, 타일 수). 특징 파일은 {work}/features/{이름}.h5에 남겨 다시 쓰면 재사용한다."""
    import h5py
    import openslide
    import torch

    from module1_recurrence.features.scripts.extract import ENCODER, encoder, extract
    from module1_recurrence.features.scripts.thumb_tiles import process

    slide, work = Path(slide), Path(work)
    name = slide.name.split(".")[0]
    path = work / "features" / f"{name}.h5"
    if not path.exists():
        (work / "tiles").mkdir(parents=True, exist_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        _, n, mpp = process(slide, work / "qc", work / "tiles")
        tiles = pd.read_csv(work / "tiles" / f"{name}.csv")
        if tiles.empty:
            raise ValueError(f"{slide}: 조직 타일 없음")
        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        print(f"tiles {n} (mpp {mpp:.3f}) -> H-optimus-0 on {device}", flush=True)
        feats = extract(encoder(device), slide, tiles, device, batch_size, workers, half=not fp32)
        mpp = float(openslide.OpenSlide(str(slide)).properties.get(openslide.PROPERTY_NAME_MPP_X, "nan"))
        with h5py.File(path, "w") as f:
            f["features"] = feats
            f["coords"] = tiles[["x", "y"]].to_numpy(dtype=np.int64)
            f.attrs.update(tile=int(tiles.tile.iloc[0]), mpp=mpp, encoder=ENCODER)
    return features_mean(path)


def features_mean(path):
    """특징 파일(.h5) → (타일 평균 벡터, 타일 수)."""
    import h5py

    with h5py.File(path, "r") as f:
        x = f["features"][:].astype(np.float32)
    return x.mean(0), len(x)


def slide_vector(args, work):
    """명령줄 인자 → 슬라이드 평균 벡터 (--features가 있으면 그 파일을 그대로 씀)."""
    if args.features:
        return features_mean(args.features)[0]
    return slide_mean(args.slide, work, args.device, args.fp32, args.batch_size, args.workers)[0]


GROUP_KO = {"low": "저위험 (< 5%)", "intermediate": "중간 위험 (5–10%)", "high": "고위험 (≥ 10%)"}


def clinical(c):
    """환자 줄 · 실행 조건. c: id · age · menopause(pre/post) · size_mm · pt(예: T1c) · grade · npos · nexam ·
    er · pr · her2(pos/neg) 또는 subtype(예: HR+/HER2-). 모르는 값은 None."""
    npos, nexam, meno = c.get("npos"), c.get("nexam"), c.get("menopause")
    parts = [f"환자 {c['id']}" if c.get("id") else "환자", f"{c['age']}세" if c.get("age") else None,
             {"post": "폐경 후", "pre": "폐경 전"}.get(meno),
             f"종양 {c['size_mm']:g} mm" if c.get("size_mm") else f"p{c['pt']}" if c.get("pt") else None,
             f"등급 {c['grade']}" if c.get("grade") else None,
             f"림프절 전이 {npos}/{nexam}" if nexam else f"림프절 전이 {npos}개" if npos is not None else None]
    title = " · ".join(p for p in parts if p)

    if c.get("subtype"):
        ok = c["subtype"].replace("−", "-") == "HR+/HER2-"
        hr = ("HR+/HER2-" if ok else f"HR+/HER2- 아님 ({c['subtype']})", ok)
    elif None in (c.get("er"), c.get("pr"), c.get("her2")):
        hr = ("HR / HER2 확인 필요", False)
    else:
        ok = (c["er"] == "pos" or c["pr"] == "pos") and c["her2"] == "neg"
        hr = ("HR+/HER2-" if ok else "HR+/HER2- 아님", ok)
    small = (c["size_mm"] <= 5) if c.get("size_mm") else str(c.get("pt") or "").startswith(("T1a", "T1mi"))
    if npos is None:
        rec = ("Oncotype 검사 권고 여부 확인 필요 (림프절 정보 없음)", False)
    elif npos == 0 and not small:
        rec = ("Oncotype 검사 권고 대상 (N0)", True)
    elif npos == 0:
        rec = ("Oncotype 검사 권고 대상 아님 (종양 ≤ 5 mm)", False)
    elif npos <= 3 and meno == "post":
        rec = ("Oncotype 검사 권고 대상 (폐경 후 림프절 1–3개)", True)
    elif npos <= 3:
        rec = ("Oncotype 검사 권고 대상 아님 (폐경 전 림프절 전이)" if meno == "pre"
               else "Oncotype 검사 권고 여부 확인 필요 (폐경 정보 없음)", False)
    else:
        rec = (f"Oncotype 검사 권고 대상 아님 (림프절 {npos}개)", False)
    return title, [hr, ("H&E 수술 슬라이드", True), rec]


# pT → 종양 크기 범위 (mm, 아래 초과 · 위 이하). 크기(size_mm)가 있으면 그것을 씀
PT_MM = {"T1mi": (0, 1), "T1a": (1, 5), "T1b": (5, 10), "T1c": (10, 20), "T1": (0, 20), "T2": (20, 50), "T3": (50, 999), "T4": (0, 999)}
# MINDACT 임상 위험 (modified Adjuvant! Online, HR+/HER2−): 저위험 = 이 크기(mm) 이하. 림프절 4개 이상은 고위험
MINDACT_MM = {(0, 1): 30, (0, 2): 20, (0, 3): 10, (1, 1): 20}


def clinical_risk(c):
    """MINDACT 임상 위험 → {level: low/high/None, label, stage}. 크기 · 등급 · 림프절 중 모르는 값이 있으면 level None."""
    npos, grade, size, pt = c.get("npos"), c.get("grade"), c.get("size_mm"), str(c.get("pt") or "").replace("p", "")
    n = None if npos is None else "N0" if npos == 0 else "N1" if npos <= 3 else "N2" if npos <= 9 else "N3"
    stage = " ".join(x for x in [f"p{pt}" if pt else f"{size:g} mm" if size else None, n] if x)
    stage = " · ".join(x for x in [stage, f"등급 {grade}" if grade else None] if x)
    rng = (size, size) if size else next((v for k, v in sorted(PT_MM.items(), key=lambda kv: -len(kv[0])) if pt.startswith(k)), None)
    level = None
    if npos is not None and None not in (grade, rng) or npos is not None and npos >= 4:
        lim = MINDACT_MM.get((min(npos, 1), grade)) if npos < 4 else None
        level = "high" if lim is None or rng[0] >= lim else "low" if rng[1] <= lim else None   # rng: (초과, 이하)
    label = {"low": "저위험", "high": "고위험", None: "확인 필요"}[level]
    return {"level": level, "label": label, "stage": stage or "임상 정보 없음", "basis": "MINDACT 임상 위험 (크기 · 등급 · 림프절)"}


GROUP_SHORT = {"low": "저위험 (< 5%)", "intermediate": "중간 위험 (5–10%)", "high": "고위험 (≥ 10%)"}


def conclusion(c, conds, prob, group, risk, agree=None):
    """결과 정리: 임상 위험 · Oncotype 검사 대상 · 모델 예측 → {headline, tone, text, strong, agreement, discordance}.
    strong: text 안에서 굵게 보일 문장 (없으면 None)."""
    label, eligible = conds[2]
    reason = label[label.find("(") + 1:label.rfind(")")] if "(" in label else ""
    who = f"{c['id']} 환자는" if c.get("id") else "이 환자는"
    pr = f"{100 * prob:.1f}%"
    strong = None
    if not eligible:
        unknown = "확인 필요" in label
        head = "Oncotype 검사 대상 확인 필요" if unknown else "Oncotype 검사 대상 아님"
        text = (f"Oncotype DX 검사 대상인지 확인이 필요합니다 ({reason})." if unknown else
                f"Oncotype DX 검사 권고 대상이 아닙니다 ({reason}).")
        text += f" H&E 기반 10년 원격 재발 확률 {pr}({GROUP_SHORT[group].split(' (')[0]})는 참고용으로만 보세요."
        tone = "muted"
    elif group == "low":
        head, tone = "Oncotype DX 저위험 예상", "low"
        strong = "Oncotype DX 결과도 저위험(RS ≤ 25)으로 판단될 가능성이 높아 내분비 치료 단독이 권고될 가능성이 높습니다."
        text = f"{who} 10년 원격 재발 확률이 {pr}로 저위험(< 5%) 구간이라, {strong}"
        if risk["level"] == "high":
            text += " 다만 임상 위험이 높으므로 Oncotype DX 결과로 확인하는 것이 좋습니다."
    elif group == "high":
        head, tone = "Oncotype DX 검사 권고", "high"
        text = {"low": f"임상 데이터상 저위험이지만 H&E 기반 재발 위험이 높으므로(10년 원격 재발 {pr}) Oncotype DX 검사를 권고합니다.",
                "high": f"임상 위험과 H&E 기반 재발 위험(10년 원격 재발 {pr})이 모두 높아 Oncotype DX 검사를 권고합니다."}.get(
            risk["level"], f"H&E 기반 재발 위험이 높으므로(10년 원격 재발 {pr}) Oncotype DX 검사를 권고합니다.")
    else:
        head, tone = "Oncotype DX 검사로 확인", "intermediate"
        text = f"{who} 10년 원격 재발 확률이 {pr}로 중간 위험(5–10%)이라 H&E만으로는 Oncotype 결과를 가늠하기 어렵습니다. Oncotype DX 검사로 확인하세요."
    out = {"headline": head, "tone": tone, "text": text, "strong": strong, "agreement": None, "discordance": None}
    if eligible and agree and agree["groups"].get(group, {}).get("n"):   # 검사 대상이 아니면 Oncotype 비교는 뺌
        g = agree["groups"][group]
        k = g["rs_high"] if group == "high" else g["n"] - g["rs_high"]
        side = "Oncotype 고위험 (RS > 25 상당)" if group == "high" else "Oncotype 고위험 아님 (RS ≤ 25 상당)"
        pct, base = round(100 * k / g["n"]), round(100 * agree["rs_high_share"])
        # 고위험 구간은 "맞을 확률" 대신 Oncotype 고위험 비율 (검사 대상 평균과 비교)
        label = "Oncotype 고위험 비율" if group == "high" else "Oncotype 결과와 맞을 확률"
        detail = (f"같은 구간 TCGA 검사 대상 {g['n']}명 중 {k}명 · 검사 대상 평균 {base}%의 약 {k / g['n'] / agree['rs_high_share']:.1f}배"
                  if group == "high" else f"같은 구간 TCGA 검사 대상 {g['n']}명 중 {k}명이 {side}")
        out["agreement"] = {"label": label, "pct": pct, "detail": detail, "k": k, "n": g["n"], "side": side,
                            "base_pct": base, "source": agree["source"]}
    if eligible:
        out["discordance"] = discordance(risk, group, agree)
    return out


LEVEL_KO = {"low": "저위험", "intermediate": "중간 위험", "high": "고위험"}


def discordance(risk, group, agree=None):
    """임상 위험과 모델 구간이 반대(임상 고 · 모델 저, 임상 저 · 모델 고)일 때 → {title, points}, 아니면 None.
    ① 임상 위험과 모델이 보는 것 ② 처방은 Oncotype DX 기준 ③ 같은 경우의 TCGA 유사 RS 일치."""
    lv = risk["level"]
    if not ((lv == "high" and group == "low") or (lv == "low" and group == "high")):
        return None
    points = ["임상 위험은 종양 크기 · 등급 · 림프절만 보고, 모델은 Oncotype처럼 종양의 유전자 발현을 봅니다.",
              "임상 위험은 참고 자료로 활용하고, 실제 처방은 Oncotype DX 결과를 기준으로 이뤄집니다."]
    bc = ((agree or {}).get("by_clinical") or {}).get(lv)
    if bc and bc[group]["n"]:
        g = bc[group]
        k = g["rs_high"] if group == "high" else g["n"] - g["rs_high"]
        side = "고위험이었습니다." if group == "high" else "고위험이 아니었습니다."
        points.append(f"같은 경우(임상 {LEVEL_KO[lv]} · 모델 {LEVEL_KO[group]})인 TCGA 검사 대상 환자 {g['n']}명 중 {k}명"
                      f"({round(100 * k / g['n'])}%)이 Oncotype(유사 RS)에서도 {side}"
                      + (" 다만 사례가 적습니다." if g["n"] < 10 else ""))
    return {"title": "임상 위험과 모델 예측이 다른 이유", "points": points}


def summarize(score, gene_z, c, note="", basis="", p=None, agree=None):
    """H&E 점수 · 유전자 예측(z, 272개) + 임상 → (결과 dict, 그림 입력 dict). 파일은 쓰지 않는다.
    agree: DB meta oncotype_agreement (있으면 결과 정리에 "Oncotype 결과와 맞을 확률"을 넣음)."""
    p = p or load()
    g = pd.DataFrame(p["genes"]).set_index("gene")
    prob = float(probability(score, p)[0])
    dz = pd.Series(gene_z, index=g.index) - pd.Series(p["low"]["gene_mean"])[g.index]
    dc = g.weight * dz / p["gene_score_sd"]
    hr = float(np.exp(p["beta"] * p["b"] * (score - p["low"]["score_mean"])))
    title, conds = clinical(c)
    risk = clinical_risk(c)
    fig = {"title": title, "conds": conds, "prob": prob, "low_prob": p["low"]["prob_mean"], "n_low": p["low"]["n"], "hr": hr,
           "dz": dz, "dc": dc, "w": g.weight, "typ": g.type, "gene_r_median": p["gene_cv_r_median"], "note": note}
    group = "low" if prob < p["cuts"][0] else "intermediate" if prob < p["cuts"][1] else "high"
    ts = dc.groupby(g.type).sum()
    top = dc.reindex(dc.abs().sort_values(ascending=False).index).head(10)
    res = {"id": c.get("id"), "title": title, "basis": basis, "score": round(float(score), 4),
           "prob_10y_distant": round(prob, 4), "group": group, "group_label": GROUP_KO[group], "cuts": p["cuts"],
           "low_risk_mean_prob": round(p["low"]["prob_mean"], 4), "score_vs_low_sd": round(float(dc.sum()), 3),
           "hazard_ratio_vs_low": round(hr, 2), "type_contribution": ts.round(3).to_dict(),
           "top_genes": [{"gene": k, "type": g.type[k], "contribution": round(float(v), 4),
                          "role": "재발 위험" if g.weight[k] > 0 else "재발 저해"} for k, v in top.items()],
           # 272개 전체 (기여 절댓값 큰 순): 화면에서 type별로 골라 보기
           "genes": [{"gene": k, "type": g.type[k], "role": "재발 위험" if g.weight[k] > 0 else "재발 저해",
                      "dz": round(float(dz[k]), 3), "contribution": round(float(dc[k]), 4), "rank": i + 1}
                     for i, k in enumerate(dc.abs().sort_values(ascending=False).index)],
           "clinical_risk": risk, "oncotype_eligible": {"label": conds[2][0], "ok": conds[2][1]},
           "conclusion": conclusion(c, conds, prob, group, risk, agree),
           "conditions": [{"label": t, "ok": ok} for t, ok in conds], "note": note,
           "model": {"name": "C2 H&E", "scores_file": p["scores_file"], "encoder": "h_optimus_0"},
           "disclaimer": "H&E 기반 연구용 추정치 (Oncotype 결과 아님, 항암 이득은 판단하지 않음)"}
    return res, fig


def report(score, gene_z, c, out, note="", basis="", p=None):
    """H&E 점수 · 유전자 예측(z, 272개) + 임상 → 그림 {out}.png와 결과 {out}.json. 결과 dict를 돌려준다."""
    res, fig = summarize(score, gene_z, c, note, basis, p)
    out = Path(out)
    draw(fig, out.with_suffix(".png"))
    res["image"] = out.with_suffix(".png").name
    out.with_suffix(".json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--slide", type=Path, help="H&E 슬라이드 (.svs · .mrxs 등 openslide 형식)")
    src.add_argument("--features", type=Path, help="이미 뽑은 특징 파일 (.h5, extract와 같은 형식)")
    ap.add_argument("--models", type=Path, required=True, help="c2_report_fit 결과 (.joblib)")
    ap.add_argument("--out", type=Path, required=True, help="그림 경로 (.png)")
    ap.add_argument("--work", type=Path, default=None)
    ap.add_argument("--device", default=None)
    ap.add_argument("--fp32", action="store_true", help="특징 추출을 fp32로 (fp16이 실패하는 GPU용, 느림)")
    ap.add_argument("--batch_size", type=int, default=128)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--id", default=None, help="화면에 쓸 환자 번호")
    ap.add_argument("--age", type=int)
    ap.add_argument("--menopause", choices=["pre", "post"])
    ap.add_argument("--size_mm", type=float)
    ap.add_argument("--grade", type=int, choices=[1, 2, 3])
    ap.add_argument("--nodes", help="양성/검사 림프절 수 (예: 8/12) 또는 양성 수")
    ap.add_argument("--er", choices=["pos", "neg"])
    ap.add_argument("--pr", choices=["pos", "neg"])
    ap.add_argument("--her2", choices=["pos", "neg"])
    ap.add_argument("--note", default="", help="③ 상자 아래 메모 (예: 실제 경과 · 병리)")
    args = ap.parse_args()

    name = args.slide.name.split(".")[0] if args.slide else args.features.stem
    x = slide_vector(args, args.work or args.out.parent / f"{name}_work")[None, :]
    import joblib

    p, m = load(), joblib.load(args.models)
    if m["genes"] != [g["gene"] for g in p["genes"]]:
        raise SystemExit("모델 유전자 목록이 c2_report_params.json과 다름 → c2_report_fit을 다시 돌릴 것")
    nodes = (args.nodes or "").split("/")
    c = {"id": args.id or name, "age": args.age, "menopause": args.menopause, "size_mm": args.size_mm, "grade": args.grade,
         "npos": int(nodes[0]) if nodes[0] else None, "nexam": int(nodes[1]) if len(nodes) > 1 else None,
         "er": args.er, "pr": args.pr, "her2": args.her2}
    res = report(float(m["score_model"].predict(x)[0]), m["gene_model"].predict(x)[0], c, args.out, args.note,
                 "TCGA HR+/HER2- 513명 전체로 학습한 H&E 모델", p)
    print(json.dumps({k: res[k] for k in ("id", "score", "prob_10y_distant", "group", "score_vs_low_sd", "hazard_ratio_vs_low")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()

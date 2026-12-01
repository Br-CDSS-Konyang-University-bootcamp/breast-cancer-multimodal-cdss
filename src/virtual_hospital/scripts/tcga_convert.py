"""TCGA-BRCA 크롭본 -> patient_state (환자 1명 = dict 1개). 가상 병원 TCGA 갈래의 규칙 M-01 (실제 값 옮기기).

src/input/script/tcga/tcga_to_patient_state.py의 사본이다 (2026-11-18 복사, mini 9d4dfd4). 원래 파일과 data/tcga_brca/는
TCGA 정답 세트 정리(chore/remove-tcga-pipeline)로 지워질 예정이라, 가상 병원이 그와 상관없이 다시 만들 수 있게 입력과 함께 옮겼다.

- 입력: data/virtual_hospital/source/tcga_brca_merging_cropped.csv (mini 크롭본 사본, 838명)
- 출력: 기본은 파일을 만들지 않는다. --out 폴더를 주면 <patient_id>.json 으로 저장한다
- 값 대응: data/dictionaries/field_vocab.csv. 사전에 없는 값이 나오면 멈춘다

usage (team_project 폴더에서):
    python -m src.virtual_hospital.scripts.tcga_convert                       # 변환만 하고 인원 수 출력
    python -m src.virtual_hospital.scripts.tcga_convert --ids TCGA-A2-A0EW --show   # 한 명 변환 결과를 화면에 출력
    python -m src.virtual_hospital.scripts.tcga_convert --out <폴더>          # 파일로 저장
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

from src.input.script.rules import GROUP_DAYS, NOT_COUNTED, annotate, load_drug_table
from src.input.script.rules import Vocab

ROOT = Path(__file__).resolve().parents[3]
CSV = ROOT / "data" / "virtual_hospital" / "source" / "tcga_brca_merging_cropped.csv"
DRUG_CLASSES = ROOT / "data" / "dictionaries" / "drug_classes.csv"

SCHEMA_VERSION = "0.1-draft6"
# 생성 시각. 실행할 때마다 바뀌지 않게 고정한다 (같은 입력 → 같은 출력)
CREATED_AT = "2026-10-15T00:00:00+09:00"

NA = re.compile(r"^\[.*\]$")
# drug_timeline 항목: '성분명 [치료 종류] d시작~d종료 (최선 반응)' 또는 '… 날짜 없음 …'
ITEM = re.compile(r"^(?P<drug>.+?) \[(?P<cls>.*?)\] (?:d(?P<s>-?\d+)~(?:d(?P<e>-?\d+)|\?)|날짜 없음)(?: \((?P<r>.+)\))?$")
ANTHRA = {"doxorubicin", "epirubicin", "liposomal doxorubicin"}
GENES = ["ESR1", "PIK3CA", "AKT1", "PTEN", "BRCA1", "BRCA2", "PALB2"]
REPORT_GENES = ["ERBB2", "ESR1", "PIK3CA", "AKT1", "PTEN", "BRCA1", "BRCA2", "PALB2"]
ONCOTREE_TYPES = ("Other, specify", "Mixed Histology (please specify)", "Medullary Carcinoma")

VOCAB = Vocab()


def load_cycle_days(path: Path = DRUG_CLASSES) -> dict[str, int]:
    df = pd.read_csv(path, encoding="utf-8-sig", dtype={"cycle_days": "Int64"}).dropna(subset=["cycle_days"])
    return {g: int(c) for g, c in df[["generic_name", "cycle_days"]].values}


CYCLE_DAYS = load_cycle_days()
DRUG_TABLE = load_drug_table(DRUG_CLASSES)


# ---------- 공통 ----------
def val(x) -> str | None:
    """괄호 코드·빈칸이면 None, 아니면 앞뒤 공백을 지운 문자열."""
    if x is None or (not isinstance(x, str) and pd.isna(x)):
        return None
    s = str(x).strip()
    return None if s == "" or NA.match(s) else s


def missing(x) -> dict:
    """괄호 코드 → 상태값 (tcga_mapping.md §2.1). [Not Evaluated] = 미시행, 나머지 = 기록 없음."""
    return {"status": "not_done"} if str(x).strip() == "[Not Evaluated]" else {"status": "not_recorded"}


def present(value, raw=None, **extra) -> dict:
    d = {"status": "present", "value": value}
    if raw is not None:
        d["raw"] = raw
    d.update(extra)
    d["source"] = None  # 가상 차트 생성 단계에서 채운다
    return d


def day(x) -> int | None:
    return int(x) if x is not None and re.fullmatch(r"-?\d+", str(x).strip()) else None


def per_item(r, col: str, n: int) -> list:
    """drug_timeline 항목 순서로 ' | '로 이은 열을 나눈다."""
    v = r[col]
    return v.split(" | ") if isinstance(v, str) else [None] * n


# ---------- 진단 (§3.1) ----------
def diagnosis(r) -> dict:
    t = r.gdc_histological_type
    if t in ONCOTREE_TYPES:
        h = VOCAB.lookup("diagnosis.histology.oncotree", r.cbio_sample_ONCOTREE_CODE)
    else:
        h = VOCAB.lookup("diagnosis.histology", t)
    raw = t if not val(r.gdc_histologic_diagnosis_other) else f"{t}: {r.gdc_histologic_diagnosis_other}"
    return {"diagnosis_date": {"status": "not_recorded"}, "histology": present(h, raw), "grade": {"status": "not_recorded"}}


# ---------- 병기 (§3.2) ----------
def tnm_part(x) -> str | None:
    v = val(x)
    if v is None:
        return None
    v = v.replace(" ", "")
    return "not_assessed" if v in ("TX", "NX", "MX") else v


def split_other(text: str) -> list[str]:
    """기타 부위 원문에 표준 부위 이름이 섞여 있으면 나눈다 (사용자 결정, 2026-10-20).
    'Lung, Bone, Liver, Brain and Skin Nodules' → ['lung', 'bone', 'liver', 'brain', 'other: Skin Nodules'].
    표준 부위 이름이 하나도 없으면 원문을 통째로 other로 둔다."""
    parts = [p.strip() for p in re.split(r",| and ", text) if p.strip()]
    known = [VOCAB.lookup("metastatic_sites", p, strict=False) for p in parts]
    if not any(known):
        return [f"other: {text}"]
    return [k or f"other: {p}" for p, k in zip(parts, known)]


def sites_from(raw_sites: str, other: str | None) -> list[str]:
    """'Bone|Other, specify' → ['bone', 'other: <기타 부위>'] (§3.2 전이 부위 규칙 6)."""
    out = []
    for x in (s.strip() for s in raw_sites.split("|")):
        site = VOCAB.lookup("metastatic_sites", x, strict=False)
        if site:
            out.append(site)
        elif x == "Other, specify":
            out += split_other(other) if other else ["other"]
        else:
            out.append(f"other: {x}")
    return out


def stage(r) -> dict:
    cols = ["gdc_ajcc_tumor_pathologic_pt", "gdc_ajcc_nodes_pathologic_pn", "gdc_ajcc_metastasis_pathologic_pm"]
    t, n, m = (tnm_part(r[c]) for c in cols)
    s = {"ctnm": {"status": "not_recorded"}}
    s["ptnm"] = present({"t": t, "n": n, "m": m, "edition": val(r.gdc_ajcc_staging_edition)},
                        " ".join(str(r[c]) for c in cols)) if t and n and m else {"status": "not_recorded"}

    g = str(r.gdc_ajcc_pathologic_tumor_stage)
    s["group"] = present("not_assessed" if g == "Stage X" else g.replace("Stage ", ""), g)

    pos, exa = val(r.gdc_lymph_nodes_examined_he_count), val(r.gdc_lymph_nodes_examined_count)
    if pos is None and exa is None:
        s["positive_ln_count"] = {"status": "not_recorded"}
    else:
        # raw는 원본 표기 그대로: 없는 쪽은 원본 코드 [Not Available]
        s["positive_ln_count"] = present({"positive": int(pos) if pos else "[Not Available]",
                                          "examined": int(exa) if exa else "[Not Available]"},
                                         f"{pos or '[Not Available]'}/{exa or '[Not Available]'}")

    s["disease_extent"] = present(r.stage_disease_extent, g)

    indicator = r.gdc_metastatic_tumor_indicator
    m0 = re.match(r"^c?M0", str(r.gdc_ajcc_metastasis_pathologic_pm).replace(" ", ""))
    if indicator == "NO":
        sites = "[Not Applicable]"
    elif m0 and indicator != "YES":
        sites = "[Not Applicable]"  # 진단 시 전이 없음 (M0) → 해당 없음 (사용자 결정, 2026-10-15)
    else:
        other = val(r.gdc_metastasis_site_other)
        raw_sites = val(r.gdc_metastasis_site) or other
        if raw_sites is None:
            sites = "[Not Available]"
        elif val(r.gdc_metastasis_site) is None:
            sites = [y for x in other.split("|") for y in split_other(x.strip())]
        else:
            sites = list(dict.fromkeys(sites_from(raw_sites, other)))
    # 진단 시 IV기인데 부위 기록이 없으면 검사가 끝나지 않은 것으로 본다 (사용자 결정, 2026-10-20)
    s["metastatic_sites"] = ({"status": "not_done"} if sites == "[Not Available]" and r.stage_disease_extent == "metastatic"
                             else present(sites, str(r.gdc_metastasis_site)))
    # 수술 가능은 지금 수술할 수 있는지의 판단이라 과거 수술 기록으로 정하지 않는다 (2026-12-01 사용자 결정,
    # 가상 병원 전 규칙 '원발 수술 기록이 있으면 수술 가능' 삭제). TCGA에는 그 판단이 없다
    s["operable"] = {"status": "not_recorded"}
    return s


# ---------- 수용체 (§3.3, schema_fields.md §5) ----------
def bin_range(b: str | None) -> list[int] | None:
    if b == "<1%":
        return [0, 0]
    m = re.fullmatch(r"(\d+)-(\d+)%", b or "")
    return [int(m[1]), int(m[2])] if m else None


def hormone(r, marker: str, status_col: str, pct_col: str) -> dict:
    """ER·PR: 구간과 판정을 모두 넣는다. 점수 열은 쓰지 않는다 (A 결정)."""
    st, pct = r[status_col], r[pct_col]
    value = {}
    rng = bin_range(val(pct))
    if rng:
        value["range"] = rng
    if val(st):
        value["result"] = VOCAB.lookup(f"receptors.{marker}.result", st)
    if not value:
        return missing(st)
    return present(value, f"{st} ({pct})", specimen="primary", observed_date=None)


def her2(r) -> tuple[dict, dict]:
    """HER2 IHC는 점수와 판정을 함께 넣고, 2+ 또는 Equivocal이면 FISH로 판정을 보정한다 (A 결정)."""
    score, st, fish = val(r.gdc_her2_ihc_score), r.gdc_her2_status_by_ihc, r.gdc_her2_fish_status
    ihc = {}
    if score is None and st == "Equivocal":
        score = "2+"  # Equivocal의 정의가 IHC 2+
    if score:
        ihc["score"] = score
    result = VOCAB.lookup("receptors.her2_ihc.result", st) if val(st) else None
    if score == "2+" or st == "Equivocal":
        adjusted = {"Negative": "negative", "Positive": "positive"}.get(fish)
        result = adjusted or ("unknown" if st == "Equivocal" else result)
    if result:
        ihc["result"] = result
    her2_ihc = present(ihc, f"IHC {r.gdc_her2_ihc_score}, {st}", specimen="primary") if ihc else missing(st)

    ish = VOCAB.lookup("receptors.her2_ish.result", fish, strict=False) if val(fish) else None
    her2_ish = present({"result": ish, "method": "FISH"}, f"FISH {fish}", specimen="primary") if ish else missing(fish)
    return her2_ihc, her2_ish


def receptors(r) -> dict:
    rec = {"er_percent": hormone(r, "er_percent", "gdc_er_status_by_ihc", "gdc_er_status_ihc_Percent_Positive"),
           "pr_percent": hormone(r, "pr_percent", "gdc_pr_status_by_ihc", "gdc_pr_status_ihc_percent_positive")}
    rec["her2_ihc"], rec["her2_ish"] = her2(r)
    rec["pdl1"] = {"status": "not_recorded"}
    return rec


# ---------- 환자 (§3.5) ----------
def patient(r) -> dict:
    meno = val(r.gdc_menopause_status)
    return {"gender": present(r.gdc_gender, r.gdc_gender),
            "age": present(int(r.gdc_age_at_diagnosis), r.gdc_age_at_diagnosis, observed_date=None),
            "menopausal_status": present(VOCAB.lookup("patient.menopausal_status", meno), meno) if meno
            else missing(r.gdc_menopause_status),
            "menopausal_basis": {"status": "not_recorded"},
            "ecog": {"status": "not_recorded"}}


# ---------- 치료 이력 (§3.6) ----------
def cycles_of(drugs: list[str], recorded: str | None, dur: int | None) -> dict | None:
    """주기 수 규칙 (§3.6 표). 병용 기록은 사전 기본값 중 큰 값."""
    days = [CYCLE_DAYS[d] for d in drugs if d in CYCLE_DAYS]
    std = max(days) if days else None
    if recorded and recorded.isdigit():
        n = int(recorded)
        if dur is not None and n > 1 and dur > 0:
            return {"value": n, "basis": "recorded", "interval_days": max(1, round(dur / (n - 1))), "interval_basis": "derived"}
        return {"value": n, "basis": "recorded", "interval_days": std, "interval_basis": "standard" if std else None}
    if std and dur is not None:
        return {"value": round(dur / std) + 1, "basis": "estimated", "interval_days": std, "interval_basis": "standard"}
    return None


def treatment(r) -> tuple[list[dict], list[str]]:
    if not isinstance(r.drug_timeline, str):
        return [], []
    items = r.drug_timeline.split(" | ")
    cyc = per_item(r, "drug_cycles", len(items))
    starts, ends = per_item(r, "drug_start_days", len(items)), per_item(r, "drug_end_days", len(items))
    met = day(r.metastasis_dx_days)
    neo = r.gdc_history_neoadjuvant_treatment == "Yes"
    out = []
    for i, it in enumerate(items):
        m = ITEM.match(it.strip())
        if m is None:
            raise ValueError(f"{r.patient_id}: drug_timeline 항목 형식을 읽을 수 없음: '{it}'")
        if m["drug"] == "unknown":
            continue
        s, e = day(starts[i]), day(ends[i])
        dur = e - s if s is not None and e is not None else None
        # setting 유도 규칙 (유도값): 전이 기준일 이후 → palliative, 진단일 전 시작한 항암 투약 → neoadjuvant (2026-10-20),
        # 선행요법 이력 + 첫 요법 → neoadjuvant, 나머지 → adjuvant
        anticancer = any(DRUG_TABLE.get(d, ("Unknown", ""))[0] not in NOT_COUNTED for d in m["drug"].split("+"))
        if met is not None and s is not None and s >= met:
            setting, rule = "palliative", "시작일 ≥ 전이 기준일"
        elif s is not None and s < 0 and anticancer:
            setting, rule = "neoadjuvant", "진단일 전 시작한 항암 투약"
        elif neo and not out:
            setting, rule = "neoadjuvant", "선행요법 이력 Yes + 첫 요법"
        else:
            setting, rule = "adjuvant", "나머지"
        drugs = m["drug"].split("+")
        cycles = cycles_of(drugs, val(cyc[i]), dur)
        out.append({"drugs": drugs, "setting": setting, "start_date": None, "end_date": None,
                    "start_day": s, "end_day": e, "duration_days": dur, "cycles": cycles, "progression_day": None,
                    "stop_reason": None,
                    "best_response": VOCAB.lookup("treatment_history.best_response", m["r"]) if m["r"] else "unknown",
                    "source": None})
    out.sort(key=lambda t: (t["start_day"] is None, t["start_day"] if t["start_day"] is not None else 0))
    progression(r, out)
    return out, items


def progression(r, items: list[dict]) -> None:
    """진단 시 IV기 환자의 첫 진행일(cBio PFS)을 그때 쓰던 요법의 progression_day에 넣는다 (사용자 결정, 2026-10-20).
    재발 환자의 PFS 사건일은 전이 기준일과 같아 넣지 않는다. 진행일에 투여 중이었거나 종료 후 30일 이내인
    전이 후 항암 투약(골 보호제·보조약 제외)이 한 요법(시작일 28일 이내)일 때만 넣고, 없거나 두 요법 이상이면 비워 둔다."""
    if r.stage_disease_extent != "metastatic" or not str(r.cbio_PFS_STATUS).startswith("1:"):
        return
    pfs = round(float(r.cbio_PFS_MONTHS) * 30.4375)
    cands = [t for t in items if t["setting"] == "palliative" and t["start_day"] is not None and t["start_day"] <= pfs
             and (t["end_day"] is None or t["end_day"] >= pfs - 30)
             and any(DRUG_TABLE.get(d, ("Unknown", ""))[0] not in NOT_COUNTED for d in t["drugs"])]
    if cands and max(t["start_day"] for t in cands) - min(t["start_day"] for t in cands) <= GROUP_DAYS:
        for t in cands:
            t["progression_day"] = pfs


# ---------- anthracycline 용량 (§3.7a) ----------
def dose(v, u, pos: int, k: int):
    v, u = val(v), val(u)
    if v is None:
        return "No value"
    parts = v.split("+")
    if len(parts) != k:
        return "No value"
    part = parts[pos].strip()
    if re.fullmatch(r"[\d.]+-[\d.]+", part):  # 범위는 최대값
        part = part.split("-")[1]
    try:
        return {"value": float(part), "unit": u or "unknown"}
    except ValueError:
        return "No value"


def anthracycline(r, items: list[str]) -> dict:
    if not items:
        return {"administered": "No value", "drugs": []}
    n = len(items)
    cols = {c: per_item(r, c, n) for c in
            ["drug_prescribed_dose", "drug_dose_units", "drug_cycles", "drug_total_dose", "drug_total_dose_units"]}
    drugs = []
    for i, it in enumerate(items):
        combo = it.split(" [")[0].split("+")
        m = ITEM.match(it.strip())
        dur = int(m["e"]) - int(m["s"]) if m and m["s"] and m["e"] else None
        for pos, d in enumerate(combo):
            if d not in ANTHRA:
                continue
            c = cycles_of([d], val(cols["drug_cycles"][i]), dur)
            drugs.append({"drug": d, "timeline_index": i, "combined_with": [x for x in combo if x != d],
                          "dose_per_admin": dose(cols["drug_prescribed_dose"][i], cols["drug_dose_units"][i], pos, len(combo)),
                          "cycles": c if c and c["basis"] == "recorded" else "No value",
                          "total_dose": dose(cols["drug_total_dose"][i], cols["drug_total_dose_units"][i], pos, len(combo)),
                          "raw": it, "source": None})
    return {"administered": "positive" if drugs else "negative", "drugs": drugs}


# ---------- 재발 (§3.7) ----------
def nte_site_list(r) -> list[str]:
    """재발·새 종양 기록의 부위 (nte_sites + nte_sites_other) -> 표준 부위 목록."""
    sites = []
    for s in str(r.nte_sites).split("; ") if val(r.nte_sites) else []:
        site = VOCAB.lookup("metastatic_sites", s, strict=False)
        if site:
            sites.append(site)
        elif s.startswith("Other"):
            sites += [y for o in str(r.nte_sites_other).split("; ") if val(o) for y in split_other(o)]
        else:
            raise ValueError(f"{r.patient_id}: field_vocab.csv에 없는 재발 부위 '{s}'")
    return list(dict.fromkeys(sites))


def recurrence(r) -> dict:
    st = r.recurrence_status
    rec = {"recurrence_date": {"status": "not_recorded"}, "adjuvant_endocrine_end_date": {"status": "not_recorded"},
           "status": present(st, val(r.nte_types))}
    if st == "distant":
        rec["metastatic_sites"] = present(nte_site_list(r) or "[Not Available]", val(r.nte_sites))
    if val(r.metastasis_dx_days) is not None:
        rec["metastasis_day"] = present(int(r.metastasis_dx_days))
    # 첫 재발일: 국소 재발일과 원격 전이 재발일 중 이른 값. 진단 시 IV기(재발 없음)는 넣지 않는다 (draft6)
    days = [day(r.locoregional_dx_days)] + ([day(r.metastasis_dx_days)] if st == "distant" else [])
    days = [d for d in days if d is not None]
    if st in ("distant", "locoregional") and days and day(r.metastasis_dx_days) != 0:
        rec["recurrence_day"] = present(min(days))
    if st in ("distant", "locoregional", "site_unknown"):
        s = val(r.nte_surgery) or ""
        rec["surgery"] = present("yes" if "YES" in s else "no" if "NO" in s else "unknown", s or None)
        rec["surgery_intent"] = present("unknown")
    if st == "locoregional":
        rec["later_distant"] = present("no")
    elif st == "distant" and val(r.locoregional_dx_days) is not None:
        rec["later_distant"] = present("yes" if int(r.locoregional_dx_days) < int(r.metastasis_dx_days) else "no")
    return rec


# ---------- 유전자 (§3.8) ----------
def variants(v: str) -> list[dict]:
    out = []
    for one in v.split("; "):
        m = re.match(r"^(\S+) \((\w+), VAF ([\d.]+)\)$", one)
        out.append({"protein_change": m[1], "variant_type": m[2], "vaf": float(m[3]), "raw": one} if m else {"raw": one})
    return out


def gene(x) -> dict:
    v = val(x)
    if v is None:
        return {"status": "not_done"}
    if v == "변이 없음":
        return {"status": "present", "result": "not_detected", "variants": [], "specimen": "primary", "source": None}
    return {"status": "present", "result": "detected", "variants": variants(v), "specimen": "primary", "source": None}


def genomic_report(r) -> list[dict]:
    """가상 NGS 보고서 원문. 입력 모듈은 이 원문을 해석하지 않고 B에게 넘긴다 (IN-7)."""
    if r.mut_sequenced != "True":
        return []
    found, none = [], []
    for g in REPORT_GENES:
        v = val(r[f"mut_{g}"])
        if v is None:
            continue
        if v == "변이 없음":
            none.append(g)
        else:
            for x in variants(v):
                found.append(f"{g} p.{x['protein_change']} ({x['variant_type']}), VAF {x['vaf'] * 100:.1f}%"
                             if "vaf" in x else f"{g} {x['raw']}")
    cna = [f"{g} amplification" if val(r[f"cna_{g}"]) == "2" else f"{g} deep deletion"
           for g in REPORT_GENES if val(r[f"cna_{g}"]) in ("2", "-2")]
    text = "종양 조직 엑솜 검사 (원발 조직). " + ". ".join(found + cna)
    if none:
        text += (". " if found or cna else "") + ", ".join(none) + ": 검출되지 않음."
    return [{"doc_id": "D1", "report_date": None, "specimen": "primary", "raw_text": text.strip()}]


# ---------- 조립 ----------
def index_day_of(r, th: list[dict]) -> int | None:
    """마지막 추적일. 그보다 늦은 투약 기록이 있으면 마지막 투약일(종료일, 없으면 시작일)로 늘린다 (사용자 결정, 2026-10-20)."""
    last = day(r.fu_last_days)
    if last is None:
        return None
    days = [t["end_day"] if t["end_day"] is not None else t["start_day"] for t in th]
    return max([last] + [x for x in days if x is not None])



def build(r) -> dict:
    th, items = treatment(r)
    reports = genomic_report(r)
    doc = {
        "schema_version": SCHEMA_VERSION,
        "patient_ref": r.patient_id,
        "created_at": CREATED_AT,
        "index_day": index_day_of(r, th),  # 판정 기준일 = 마지막 추적일 (draft6)
        "documents": [{"doc_id": "D1", "doc_type": "molecular", "doc_date": None}] if reports else [],
        "fields": {
            "diagnosis": diagnosis(r),
            "stage": stage(r),
            "receptors": receptors(r),
            "proliferation": {"ki67_percent": {"status": "not_recorded"}},
            "patient": patient(r),
            "treatment_history": th,
            "anthracycline_drug_dose": anthracycline(r, items),
            "neoadjuvant_response": {"pcr": {"status": "not_recorded"}, "rcb": {"status": "not_recorded"}},
            "recurrence": recurrence(r),
            "molecular": {"mutations": {g: gene(r[f"mut_{g}"]) for g in GENES}},
            "genomic_reports": reports,
        },
        "conflicts": [],
    }
    follow_recurrence_sites(doc["fields"], nte_site_list(r) if r.stage_disease_extent == "metastatic" else None)
    return annotate(doc, DRUG_TABLE)  # 차수 3칸과 간주 규칙 (src/input/script/rules.py, draft6)


def follow_recurrence_sites(fields: dict, later: list[str] | None = None) -> None:
    """진단 시 전이 부위와 재발 부위가 다르면 재발 기록을 따른다 (사용자 결정, 2026-10-20). raw는 진단 시 원문 그대로.
    진단 시 IV기는 재발이 아니라 재발 부위 칸이 없으므로, 이후 원격 전이 기록의 부위(later)를 따른다 (2026-10-22)."""
    s = fields["stage"]["metastatic_sites"]
    rc = later if later is not None else (fields["recurrence"].get("metastatic_sites") or {}).get("value")
    if isinstance(s.get("value"), list) and isinstance(rc, list) and rc and s["value"] != rc:
        s["value"] = list(rc)


def load_rows(csv: Path = CSV) -> pd.DataFrame:
    return pd.read_csv(csv, dtype=str)


def convert(df: pd.DataFrame) -> dict[str, dict]:
    """크롭본 행들 -> {patient_id: patient_state}."""
    return {r.patient_id: build(r) for _, r in df.iterrows()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", nargs="*", help="환자 ID (없으면 전체)")
    ap.add_argument("--out", type=Path, help="저장할 폴더. 주지 않으면 파일을 만들지 않는다")
    ap.add_argument("--show", action="store_true", help="변환 결과 JSON을 화면에 출력")
    args = ap.parse_args(argv)

    df = load_rows()
    if args.ids:
        unknown = set(args.ids) - set(df.patient_id)
        if unknown:
            raise SystemExit(f"크롭본에 없는 환자: {sorted(unknown)}")
        df = df[df.patient_id.isin(args.ids)]
    docs = convert(df)
    if args.show:
        for doc in docs.values():
            print(json.dumps(doc, ensure_ascii=False, indent=2))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        for pid, doc in docs.items():
            (args.out / f"{pid}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{len(docs):,}명 -> {args.out}")
    else:
        print(f"{len(docs):,}명 변환 (파일은 만들지 않음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

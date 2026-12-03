"""[4] 화면 1 의사 확정값(confirmed_state)만으로 B 입력 만들기 (handoff_confirmed_state_to_B.md §6 6번, 2026-12-03).

recommend()·make_conditions_checker()는 patient_state를 받지 않는다. 확정값에서 B 읽기 함수(질문지, 마커 관문, 후처리,
안전 확인, 참고란, 급여 조건 판정)가 쓰는 patient_state 모양의 상태를 만든다 (state_from_confirmed). 읽기 함수는 그대로 두고
입력만 확정값으로 바꾼 것이다. 확정값에 없는 칸은 상태에도 없어 '알 수 없음'이 된다 (patient_state로 채우지 않는다).

- 환자: sex → gender, age_at_diagnosis → age, menopausal_status, ecog, comorbidities, visceral_crisis,
  cardiac_risk → cardiac_history, mediastinal_radiation
- 진단: grade, histology
- 병기: stage.ct·cn → ctnm, stage.pt·pn → ptnm, stage.ypt·ypn·yp_size_mm → yptnm, c·p 크기, 병기군, 림프절 수, 수술 가능
  (N은 양성·음성만 확정하므로 N1·N0·NX로 적는다. 급여 조건은 양성·음성만 본다)
- pCR, PD-L1 점수 (markers.PD-L1.detail), 재발 (recurrence_type → 재발 종류·재발 부위 근치 수술), 재발·전이일, 전이 부위
- 기준일 나이·4주 이내 투여, 간주 차수, 이전 요법 (prior_regimens → treatment_history), anthracycline 누적 용량
- biomarker_record: 아형, 분자 아형, 병기 범주, 차수, 마커를 확정값으로 덮고, 이전 치료 계열을 확정 이전 요법으로 다시 센다.
  biomarker_record가 없으면 확정값만으로 만든다 (검사 권고 tests_needed는 비어 있음)

영상 소견(imaging_findings)은 옮기지 않는다. 급여 '영상으로 골전이 입증'은 확정값 bone_metastasis_imaging으로 판정한다.
"""
import copy
import csv

from .conditions_eval import DRUG_CLASSES_CSV

MERGED_GENES = {"gBRCA": ("gBRCA1", "gBRCA2"), "sBRCA": ("sBRCA1", "sBRCA2")}   # input confirmed.py와 같은 이름
EMPTY = (None, "not_recorded", "not_applicable", "unknown")
N_CATEGORY = {"positive": "N1", "negative": "N0", "not_assessed": "NX"}   # 확정 N(양성·음성) → 범주 (급여 판정은 양성·음성만 봄)
# 차수 간주 규칙 (schemas confirmed_state deemed_lines). 화면 1은 전이성에서만 보여 저장한다
DEEMED_RULES = ("DEEM-ANTHRA-TAXANE", "DEEM-SG-1Y", "DEEM-HER2ADC-6M", "DEEM-ENDO-ADJ-1Y")
RECURRENCE = {"none": "none", "distant": "distant", "locoregional_curative": "locoregional", "locoregional_other": "locoregional"}


def _items(confirmed_state):
    return (confirmed_state or {}).get("items") or {}


def confirmed_values(confirmed_state):
    """{항목 키: 확정값} (마커는 'markers.HER2'). 확정값이 빈 칸은 넣지 않는다."""
    items = _items(confirmed_state)
    flat = {k: v for k, v in items.items() if k != "markers"}
    flat.update({f"markers.{m}": v for m, v in (items.get("markers") or {}).items()})
    return {k: v["confirmed"] for k, v in flat.items() if isinstance(v, dict) and v.get("confirmed") is not None}


def _cell(value):
    """patient_state 칸 하나. 확정값이 비었거나 기록 없음·해당 없음이면 값 없는 칸."""
    if value in EMPTY:
        return {"status": "not_recorded"}
    return {"status": "present", "value": value}


def _merge_genes(statuses):
    """gBRCA1·2 → gBRCA (input confirmed._merge_genes와 같은 규칙)."""
    s = [x for x in statuses if x is not None]
    if not s:
        return None
    if "positive" in s:
        return "positive"
    if "vus" in s:
        return "vus"
    if all(x == "negative" for x in s) and len(s) == len(statuses):
        return "negative"
    if "unknown" in s or "negative" in s:
        return None
    return "not_done" if "not_done" in s else "not_recorded"


def _history(regimens):
    """확정 prior_regimens → treatment_history 줄 (B·급여 판정이 읽는 칸만)."""
    rows = []
    for r in regimens or []:
        start, end = r.get("start_day"), r.get("end_day")
        cycles = r.get("cycles")
        row = {"drugs": list(r.get("drugs") or []), "setting": r.get("setting"), "start_day": start, "end_day": end,
               "duration_days": end - start if isinstance(start, int) and isinstance(end, int) else None,
               "endocrine_line": r.get("line_endocrine"), "chemo_line": r.get("line_chemo"),
               "best_response": None if r.get("response") in (None, "unknown") else r.get("response"),
               "stop_reason": r.get("stop_reason"), "progression_day": r.get("progression_day"),
               "ongoing": r.get("ongoing"),
               "cycles": {"value": cycles["value"], "interval_days": cycles.get("interval_days")} if cycles else None}
        if r.get("doses"):
            row["doses"] = [dict(d) for d in r["doses"]]
        rows.append(row)
    return rows


NON_ANTICANCER_CLASSES = {"Supportive Care", "Bone-modifying Agent", "Unknown", "Other"}   # B assess()와 같은 값


def _drug_class_map():
    if not hasattr(_drug_class_map, "cache"):
        with open(DRUG_CLASSES_CSV, encoding="utf-8-sig") as fh:
            _drug_class_map.cache = {r["generic_name"]: r["drug_class"] for r in csv.DictReader(fh)}
    return _drug_class_map.cache


def _prior_classes(regimens):
    """B assess()의 prior_drug_classes와 같은 규칙 (약마다 drug_class, 항암제가 아닌 계열은 뺌)."""
    classes = _drug_class_map()
    return sorted({classes.get(d, "Unknown") for r in regimens or [] for d in r.get("drugs") or []}
                  - NON_ANTICANCER_CLASSES)


def _tnm(t, n, **extra):
    if t in EMPTY and n in EMPTY and all(v in EMPTY for v in extra.values()):
        return {"status": "not_recorded"}
    value = {"t": None if t in EMPTY else t, "n": N_CATEGORY.get(n), "m": None,
             **{k: (None if v in EMPTY else v) for k, v in extra.items()}}
    return {"status": "present", "value": value}


def state_from_confirmed(confirmed_state):
    """확정값 → B 읽기 함수가 쓰는 patient_state 모양의 상태 (확정값에 없는 칸은 없음)."""
    v = confirmed_values(confirmed_state)
    g = v.get
    # 조기 결정에서 화면 1이 해당 없다고 잠가 저장하지 않은 칸은 '해당 없음'으로 채운다 (screen1 ROWS, drop_not_applicable):
    # 재발 유형(전이성·국소 재발에서만 보임) → 재발 없음, 차수 간주(전이성에서만) → 모두 해당 없음
    if g("setting.disease") in ("early", "locally_advanced"):
        v.setdefault("recurrence_type", "none")
        v.setdefault("deemed_lines", {r: "not_applicable" for r in DEEMED_RULES})
    sex = g("sex")
    patient = {"gender": _cell(sex.upper() if isinstance(sex, str) else None), "age": _cell(g("age_at_diagnosis")),
               "menopausal_status": _cell(g("menopausal_status")), "ecog": _cell(g("ecog")),
               "comorbidities": _cell(g("comorbidities") or None), "visceral_crisis": _cell(g("visceral_crisis")),
               "cardiac_history": _cell(g("cardiac_risk")), "mediastinal_radiation": _cell(g("mediastinal_radiation"))}
    ln = g("stage.positive_ln_count")
    stage = {"ctnm": _tnm(g("stage.ct"), g("stage.cn")), "ptnm": _tnm(g("stage.pt"), g("stage.pn")),
             "yptnm": _tnm(g("stage.ypt"), g("stage.ypn"), residual_size_mm=g("stage.yp_size_mm")),
             "clinical_size_mm": _cell(g("stage.c_size_mm")), "pathologic_size_mm": _cell(g("stage.p_size_mm")),
             "group": _cell(g("stage.group")), "operable": _cell(g("operable")),
             "positive_ln_count": _cell({"positive": ln, "examined": None} if isinstance(ln, int) else None)}
    rtype = g("recurrence_type")
    recurrence = {"status": _cell(RECURRENCE.get(rtype)), "metastatic_sites": _cell(g("metastatic_sites")),
                  "recurrence_day": _cell(g("recurrence_day")), "metastasis_day": _cell(g("metastasis_day"))}
    if rtype == "locoregional_curative":   # 재발 부위 근치 수술 (급여 '절제 가능한 국소 재발')
        recurrence.update(surgery=_cell("yes"), surgery_intent=_cell("curative"))
    pdl1 = (((_items(confirmed_state).get("markers") or {}).get("PD-L1") or {}).get("detail") or {})
    pdl1 = {k: pdl1[k] for k in ("assay", "score_type", "score") if k in pdl1}
    anthra = g("anthracycline_cumulative")
    fields = {
        "patient": patient,
        "diagnosis": {"grade": _cell(g("grade")), "histology": _cell(g("histology"))},
        "stage": stage,
        "neoadjuvant_response": {"pcr": _cell(g("pcr"))},
        "receptors": {"pdl1": _cell(pdl1 or None)},
        "recurrence": recurrence,
        "at_index": {"age": g("age_at_index"),
                     "recent_therapy_28d": {"status": g("recent_therapy_28d")} if g("recent_therapy_28d") else None},
        "deemed_lines": [{"rule_id": k, "status": s} for k, s in (g("deemed_lines") or {}).items()],
    }
    # 조기 결정에서 이전 요법 칸이 없으면 '받은 적 없음' (화면 1이 이전 요법이 없을 때 그 칸을 잠그고 저장하지 않는다.
    # conditions_eval.with_confirmed의 no_prior_regimens와 같은 규칙). 전이성은 필수 칸이라 없으면 알 수 없음으로 둔다
    if "prior_regimens" in v or g("setting.disease") in ("early", "locally_advanced"):
        fields["treatment_history"] = _history(v.get("prior_regimens") or [])
    if isinstance(anthra, dict):
        fields["anthracycline_drug_dose"] = {
            "administered": "positive" if anthra else "negative",
            "drugs": [{"drug": d, "total_dose": dose if isinstance(dose, dict) else None} for d, dose in anthra.items()]}
    return {"patient_ref": (confirmed_state or {}).get("patient_ref"), "index_day": (confirmed_state or {}).get("index_day"),
            "fields": fields}


def biomarker_view(record, confirmed_state):
    """biomarker_record 사본을 확정값(아형·분자 아형·병기 범주·차수·마커·이전 치료 계열)으로 덮는다. 받은 값은 바꾸지 않는다.
    record가 없으면 확정값만으로 만든다."""
    v = confirmed_values(confirmed_state)
    record = record or {"patient_ref": (confirmed_state or {}).get("patient_ref"), "records": [], "setting": {},
                        "tests_needed": []}
    out = {**record, "setting": dict(record.get("setting") or {}), "records": [dict(r) for r in record.get("records") or []]}
    for key in ("subtype", "molecular_subtype"):
        if key in v:
            out[key] = v[key]
    for key, name in (("setting.disease", "disease"), ("setting.line_endocrine", "line_endocrine"),
                      ("setting.line_chemo", "line_chemo")):
        if key in v:
            out["setting"][name] = v[key]
    if "prior_regimens" in v:
        out["setting"]["prior_drug_classes"] = _prior_classes(v["prior_regimens"])
    by_marker = {r["marker"]: r for r in out["records"]}
    for key, status in v.items():
        if not key.startswith("markers."):
            continue
        marker = key.split(".", 1)[1]
        names = MERGED_GENES.get(marker, (marker,))
        current = [by_marker.get(n, {}).get("status") for n in names]
        if (_merge_genes(current) if len(names) > 1 else current[0]) == status:
            continue   # 같은 값이면 B 판정 근거(규칙·이유)를 그대로 둔다 (gBRCA1만 양성인 환자의 gBRCA2 지키기)
        for name in names:
            rec = by_marker.get(name)
            if rec is None:
                rec = by_marker[name] = {"marker": name}
                out["records"].append(rec)
            rec.update(status=status, reason=f"화면 1 의사 확정값 (B 판정 {rec.get('status') or '없음'})",
                       rule_id="SCREEN1-CONFIRMED", rag_tags=[])
    return out


def inputs(confirmed_state, record=None):
    """(B 읽기 함수용 상태, 확정값으로 덮은 biomarker_record)."""
    return state_from_confirmed(confirmed_state), biomarker_view(copy.deepcopy(record) if record else None, confirmed_state)

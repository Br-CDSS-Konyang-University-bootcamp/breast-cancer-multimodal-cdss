"""[4] 화면 1 의사 확정값(confirmed_state)을 B 입력으로 (handoff_confirmed_state_to_B.md §6 6번 1·2단계, 2026-12-03).

C 검색은 confirmed_state만 읽는데 B(질문지·마커 관문·후처리)와 급여 조건 판정은 patient_state와 assess() 결과를 읽어,
의사가 화면 1에서 고친 값이 검색에만 반영되었다. recommend()·make_conditions_checker()는 confirmed_state를 받으면
apply_confirmed()로 입력을 바꾼 뒤 판정한다.

원칙: 확정값이 기준이다. 의사가 바꾸지 않은 칸(confirmed == system)은 같은 patient_state 값에서 만든 것이라 patient_state를
그대로 읽는다. 확정값은 patient_state보다 거칠다 (T·크기는 c/p 중 하나, N은 양성·음성, 투약은 기준일까지만). 의사가 바꾼 칸만
B가 읽는 자리에 넣는다:
- biomarker_record: subtype, setting.disease, molecular_subtype, markers.*, (이전 요법을 바꾸면) setting.prior_drug_classes
- patient_state: menopausal_status, metastatic_sites, recurrence_day, metastasis_day, prior_regimens(→ treatment_history),
  deemed_lines, visceral_crisis, sex, age_at_diagnosis, histology, ecog (2단계)
- 급여 조건 칸 값 (patient_state["_confirmed_edits"], conditions_eval._value가 먼저 읽음): T·N·크기(c/p), 림프절 수, 병기군,
  등급, pCR, 수술 가능, 기준일 나이, 심장 병력, 종격동 방사선, anthracycline 누적 용량, 재발 종류,
  선행 뒤 ypT·ypN·잔존 크기 (2단계, 선행 뒤 보조 행이 pT·pN·병리 크기 대신 읽는 값)

확정값에 칸이 없어 화면 1에서 고칠 수 없는 값은 patient_state에서만 읽는다 (PATIENT_STATE_ONLY).
"""
import copy
import csv

from .conditions_eval import DRUG_CLASSES_CSV

# 확정값에 칸이 없거나 화면 1에서 고칠 수 없는 값: (patient_state 칸, 읽는 곳).
# 성별·진단 시 나이·ypTNM·조직형·ECOG는 2단계(2026-12-03)에서 확정 칸으로 옮겼다
PATIENT_STATE_ONLY = {
    "receptors.pdl1 (22C3 CPS 점수)": "급여 pdl1_22c3_cps (PD-L1 양성·음성은 markers로 확정. 점수는 markers.PD-L1.detail에 있지만 화면 1에서 고치지 않음)",
    "patient.comorbidities": "B 참고란 (쓰지 못하는 약 계열은 contraindicated_classes로 확정)",
    "imaging_findings": "급여 bone_metastasis (bone_metastasis_imaging을 확정하면 그 값)",
    "recurrence.surgery, surgery_intent": "급여 recurrence_operable (recurrence_type을 바꾸면 그 값)",
}

MERGED_GENES = {"gBRCA": ("gBRCA1", "gBRCA2"), "sBRCA": ("sBRCA1", "sBRCA2")}   # input confirmed.py와 같은 이름


def edited(confirmed_state):
    """의사가 바꾼 칸 {항목 키: 확정값}. 마커는 'markers.HER2'. 확정값이 비었으면 넣지 않는다."""
    items = (confirmed_state or {}).get("items") or {}
    flat = {k: v for k, v in items.items() if k != "markers"}
    flat.update({f"markers.{m}": v for m, v in (items.get("markers") or {}).items()})
    return {k: v["confirmed"] for k, v in flat.items()
            if isinstance(v, dict) and v.get("confirmed") is not None and v.get("confirmed") != v.get("system")}


def _basis(confirmed_state, key):
    item = ((confirmed_state or {}).get("items") or {}).get(key) or {}
    return (item.get("detail") or {}).get("basis")


def _cell(value):
    return {"status": "present", "value": value}


def _value_cell(value):
    """확정값 not_recorded는 patient_state의 빈 칸 (status not_recorded)."""
    return {"status": "not_recorded"} if value == "not_recorded" else _cell(value)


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


def biomarker_view(record, confirmed_state, changes=None):
    """biomarker_record 사본에 의사가 바꾼 아형·병기 범주·분자 아형·마커를 넣는다. 받은 값은 바꾸지 않는다."""
    changes = edited(confirmed_state) if changes is None else changes
    out = {**record, "setting": dict(record.get("setting") or {}), "records": [dict(r) for r in record.get("records") or []]}
    if "subtype" in changes:
        out["subtype"] = changes["subtype"]
    if "molecular_subtype" in changes:
        out["molecular_subtype"] = changes["molecular_subtype"]
    if "setting.disease" in changes:
        out["setting"]["disease"] = changes["setting.disease"]
    by_marker = {r["marker"]: r for r in out["records"]}
    for key, status in changes.items():
        if not key.startswith("markers."):
            continue
        marker = key.split(".", 1)[1]
        names = MERGED_GENES.get(marker, (marker,))
        current = [by_marker.get(n, {}).get("status") for n in names]
        if (_merge_genes(current) if len(names) > 1 else current[0]) == status:
            continue
        for name in names:
            rec = by_marker.get(name)
            if rec is None:
                rec = by_marker[name] = {"marker": name}
                out["records"].append(rec)
            rec.update(status=status, reason=f"화면 1 의사 확정값 (B 판정 {rec.get('status') or '없음'})",
                       rule_id="SCREEN1-CONFIRMED", rag_tags=[])
    return out


def _condition_edits(changes, confirmed_state):
    """급여 조건 칸 이름(D FIELDS) → 의사가 바꾼 값. conditions_eval._value가 patient_state보다 먼저 읽는다."""
    out = {}
    # T·N·크기는 확정값 detail.basis(c/p)에 맞는 칸 하나만 바꾼다 (basis가 없으면 병리로 본다: input confirmed._size 기본값)
    staged = {"stage.t": ("ct_stage", "pt_stage", lambda v: v),
              "stage.n": ("cn_status", "pn_status", lambda v: v if v in ("positive", "negative") else None),
              "stage.size_mm": ("clinical_size_mm", "pathologic_size_mm",
                                lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None)}
    for key, (clinical, pathologic, conv) in staged.items():
        if key in changes:
            out[clinical if _basis(confirmed_state, key) == "c" else pathologic] = conv(changes[key])
    simple = {"stage.positive_ln_count": "positive_ln_count", "stage.group": "stage_group", "grade": "grade",
              "pcr": "pcr", "operable": "operable", "age_at_index": "age_at_index"}
    for key, field in simple.items():
        if key in changes:
            v = changes[key]
            out[field] = None if v in ("not_recorded", "not_applicable", "unknown") else v
    for key, field in (("cardiac_risk", "cardiac_history"), ("mediastinal_radiation", "mediastinal_radiation")):
        if key in changes:
            out[field] = {"yes": True, "no": False}.get(changes[key])
    if "recurrence_type" in changes:
        rt = changes["recurrence_type"]
        out["recurrence"] = {"none": "none", "distant": "distant"}.get(rt, "locoregional")
        out["recurrence_operable"] = "yes" if rt == "locoregional_curative" else None
    if "anthracycline_cumulative" in changes:
        out["anthracycline_cumulative"] = changes["anthracycline_cumulative"]
    # 선행 뒤 수술 병기: conditions_eval은 선행요법 환자의 pT·pN·병리 크기 칸을 yptnm에서 읽는다 (POST_NEO_FIELDS)
    for key, (field, conv) in {"stage.yp_t": ("pt_stage", staged["stage.t"][2]),
                               "stage.yp_n": ("pn_status", staged["stage.n"][2]),
                               "stage.yp_size_mm": ("pathologic_size_mm", staged["stage.size_mm"][2])}.items():
        if key in changes:
            out[field] = None if changes[key] == "not_applicable" else conv(changes[key])
    return out


def apply_confirmed(patient_state, record, confirmed_state):
    """(patient_state, biomarker_record) → 의사가 바꾼 확정값을 넣은 사본 둘. confirmed_state가 없으면 그대로."""
    changes = edited(confirmed_state)
    if not changes:
        return patient_state, record
    ps = copy.deepcopy(patient_state or {})
    fields = ps.setdefault("fields", {})
    patient = fields.setdefault("patient", {})
    if "menopausal_status" in changes:
        patient["menopausal_status"] = _cell(changes["menopausal_status"])
    if "visceral_crisis" in changes:
        patient["visceral_crisis"] = _cell(changes["visceral_crisis"])
    if "sex" in changes:
        patient["gender"] = _cell(changes["sex"].upper())
    if "age_at_diagnosis" in changes:
        patient["age"] = _cell(changes["age_at_diagnosis"])
    if "ecog" in changes:
        patient["ecog"] = _value_cell(changes["ecog"])
    if "histology" in changes:
        fields.setdefault("diagnosis", {})["histology"] = _value_cell(changes["histology"])
    recurrence = fields.setdefault("recurrence", {})
    for key in ("recurrence_day", "metastasis_day"):
        if key in changes:
            v = changes[key]
            recurrence[key] = _cell(v) if isinstance(v, int) else {"status": "not_applicable"}
    if "metastatic_sites" in changes:
        recurrence["metastatic_sites"] = _cell(list(changes["metastatic_sites"]))
    if "deemed_lines" in changes:
        fields["deemed_lines"] = [{"rule_id": k, "status": v} for k, v in changes["deemed_lines"].items()]
    br = biomarker_view(record, confirmed_state, changes)
    if "prior_regimens" in changes:
        fields["treatment_history"] = _history(changes["prior_regimens"])
        br["setting"]["prior_drug_classes"] = _prior_classes(changes["prior_regimens"])
    ps["_confirmed_edits"] = _condition_edits(changes, confirmed_state)
    return ps, br

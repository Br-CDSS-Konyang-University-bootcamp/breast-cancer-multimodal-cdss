"""[4] 급여 조건 판정기 (PROJECT.md §15.5 급여 분류 로직, D README "판정 쪽(B)", D 결정 안건 B2).

D의 급여 청크 `reimbursement.conditions`를 환자와 맞춰 본다. 규칙 코드만 쓰고 LLM·외부 API는 쓰지 않는다.
D 코드는 불러오지 않고 공용 형식(schemas/chunk.json, src/reimbursement/schema_proposal.md "읽는 법")만 읽는다.

결과는 세 값이다: True(충족) / False(불충족) / None(알 수 없음).
- 조건 항목: {id, field, op, value, text[, of][, unless]}. field마다 환자 JSON 위치는 D의 conditions.FIELDS 설명을 따른다
- all_of: 모두 만족. any_of: 묶음마다 항목 하나 이상, 묶음끼리는 "그리고"
- any_of_exceptions: 예외 하나의 all_of를 모두 만족하면 any_of가 실패해도 통과
- unless: 항목이 실패해도 unless를 만족하면 통과
- 바이오마커 status가 판정값(positive·negative·low·ultralow)이 아니면 알 수 없음. vus는 eq positive가 거짓 (음성 처리)
- 환자 JSON에 칸이 없거나 값이 없으면 알 수 없음
행 판정: 하나라도 거짓이면 not_met, 거짓 없이 알 수 없음이 있으면 unknown, 모두 참이면 met.
"""
import csv
import math
from pathlib import Path

DRUG_CLASSES_CSV = Path(__file__).resolve().parents[2] / "data" / "dictionaries" / "drug_classes.csv"
# T0 (원발 종양 없음, 선행요법 뒤 ypT0)은 Tis보다 낮다. 조건에 T0는 없지만 환자 값이 T0면 비교할 수 있어야 한다 (2026-12-03)
T_ORDER = ["T0", "Tis", "T1mi", "T1a", "T1b", "T1c", "T2", "T3", "T4a", "T4b", "T4c", "T4d"]
JUDGED = {"positive", "negative", "low", "ultralow"}
LINE_RULE_MIN = {"1차": (1, 1), "1차 이상": (1, None), "2차": (2, 2), "2차 이상": (2, None), "3차 이상": (3, None)}
LINE_STAGE_COUNT = {"palliative_endocrine": "endocrine_line", "palliative_chemo": "chemo_line"}
# D가 unmapped로 둔 공고 문구의 확인 기준 (B 사전, 2026-12-02): phrase가 들어간 unmapped 글이면 check를 이유에 적는다
UNMAPPED_CHECKS_CSV = DRUG_CLASSES_CSV.parent / "unmapped_checks.csv"


def _unmapped_check(text):
    """unmapped 공고 구절 → 사전의 확인 기준 문장 (없으면 None)."""
    if not hasattr(_unmapped_check, "rows"):
        with open(UNMAPPED_CHECKS_CSV, encoding="utf-8-sig") as fh:
            _unmapped_check.rows = [r for r in csv.DictReader(fh) if r.get("phrase")]
    return next((r["check"] for r in _unmapped_check.rows if r["phrase"] in (text or "")), None)


RECURRED = ("distant", "locoregional", "site_unknown")   # D FIELDS '재발성'


def _has_recurrence(patient_state):
    """재발이 있는 환자인가 (recurrence.status가 RECURRED 중 하나)."""
    rec = ((patient_state or {}).get("fields") or {}).get("recurrence") or {}
    return _present(rec.get("status")) in RECURRED


ADJ_RELAPSE_DAYS = 183   # 6개월 (HER2 조기 재발·심평원 간주와 같은 183일)


def _relapse_after_adjuvant_6m(patient_state, record):
    """'※ 수술후보조요법 치료 종료 후 6개월 이후 재발한 경우 포함' (고식 1차 pembrolizumab r06·r07).
    팀 결정 (A 2026-12-08, D #211): 보조요법을 받은 환자는 종료 후 6개월(183일)이 지나 재발해야 급여, 6개월 안 재발은 제외
    (KEYNOTE-355 대상: 완치 목적 치료 종료 후 6개월 이상 지나 재발). 보조요법을 받지 않았거나 재발이 아닌 전이(진단 시 IV기)는
    이 구절로 빠지지 않는다. 투여 중 재발은 종료일이 재발일보다 늦어 제외된다."""
    fields = (patient_state or {}).get("fields") or {}
    if fields.get("treatment_history") is None:
        return None
    adj = {"setting": ["adjuvant"]}
    if not _entries(fields, adj):
        return True
    rec = fields.get("recurrence") or {}
    status = _present(rec.get("status"))
    if status == "none":
        return True
    if status not in RECURRED:
        return None
    days = _days_since(fields, adj, _present(rec.get("recurrence_day")))
    return None if days is None else days > ADJ_RELAPSE_DAYS


# D가 human_review로 둔 공고 구절 중 팀이 해석을 정한 것 → (판정 함수, 이유 문장). 구절은 공백을 빼고 맞춘다
HUMAN_REVIEW_RULES = {
    "수술후보조요법치료종료후6개월이후재발한경우포함":
        (_relapse_after_adjuvant_6m, "수술후보조요법 종료 후 6개월 이후 재발 (6개월 이내 재발 제외, 팀 결정 2026-12-08)"),
}


def _human_review_rule(text):
    t = "".join((text or "").split())
    return next((v for k, v in HUMAN_REVIEW_RULES.items() if k in t), None)


def _exception_item(it, patient_state, record):
    """any_of_exceptions 항목 판정. 예외의 '국소진행성'(disease = locally_advanced)은 원발 병변(stage III) 뜻이라 재발 환자에게는
    거짓이다. 진단 시 범주가 locally_advanced로 남은 국소 재발 환자에게 '절제 불가능한 국소진행성' 예외를 쓰지 않는다
    (D #194 답, 2026-12-02: 팀 사전에서 국소진행성과 국소 재발성은 다른 용어. 지금 이 예외를 쓰는 행은 고식 2차 이상 r21)."""
    if it.get("field") == "disease" and it.get("op") == "eq" and it.get("value") == "locally_advanced" \
            and _has_recurrence(patient_state):
        return False
    return evaluate_item(it, patient_state, record)


def _deem_rule(entry):
    """counts_as_prior_line 한 줄 -> A의 deemed_lines rule_id (D schema_proposal.md "차수 간주 규칙" 표).
    D가 rule_id를 적었으면 그 규칙을 그대로 본다 (D 요청 2026-10-22). 없으면 대응표로 맞춘다:
    anthracycline·taxane 포함 선행·보조 -> DEEM-ANTHRA-TAXANE, 종료 1년 이내 재발 -> DEEM-SG-1Y. 못 맞추면 None."""
    if entry.get("rule_id"):
        return entry["rule_id"]
    drugs = set(entry.get("drugs") or [])
    if {"anthracycline", "taxane"} <= drugs:
        return "DEEM-ANTHRA-TAXANE"
    if entry.get("within_days") == 365:
        return "DEEM-SG-1Y"
    return None


# ------------------------------------------------------------ 세 값 논리
def _and(values):
    values = list(values)
    if any(v is False for v in values):
        return False
    return None if any(v is None for v in values) else True


def _or(values):
    values = list(values)
    if any(v is True for v in values):
        return True
    return None if any(v is None for v in values) else False


# ------------------------------------------------------------ 환자 값 읽기
# 환자 칸 yes/no를 D 조건의 true/false로 읽는 조건 (LVEF 수치는 공고 기준을 D가 적은 뒤 연결한다)
YES_NO_FIELDS = ("cardiac_history", "mediastinal_radiation")
# 값 자체가 true/false인 조건. 그 밖의 조건에서 _value가 bool을 돌려주면 항목을 바로 정한 것이다
BOOL_FIELDS = ("bone_metastasis",) + YES_NO_FIELDS
def _present(field):
    """patient_state 칸 하나의 값. 값이 없으면 None."""
    return field.get("value") if isinstance(field, dict) and field.get("status") == "present" else None


# 화면 1에서 의사가 확정한 값(confirmed_state items) 중 급여 조건 판정에 먼저 쓰는 것 (2026-12-02).
# 조건 field -> (confirmed_state 항목, 값 바꾸기). 확정 값이 없으면(빈 칸·unknown) 예전처럼 patient_state를 읽는다.
# 의사가 화면 1에서 채우는 칸인데 판정기가 읽지 않아, 채워도 '조건 확인 필요'가 남던 것. 그 밖의 칸은 make_conditions_checker가
# 확정값으로 만든 상태(confirmed_input.state_from_confirmed)에서 읽는다 (handoff_confirmed_state_to_B.md §6 6번, 2026-12-03)
CONFIRMED_FIELDS = {"menopause": ("menopausal_status", lambda v: v),
                    "bone_metastasis": ("bone_metastasis_imaging", {"yes": True, "no": False}.get),
                    "recent_therapy_28d": ("recent_therapy_28d", lambda v: v if v in ("yes", "no") else None)}


def with_confirmed(patient_state, confirmed_state):
    """patient_state에 판정용 확정값(_confirmed)을 붙인 사본. confirmed_state가 없으면 그대로.
    _confirmed["no_prior_regimens"]: 의사가 확정한 이전 요법이 빈 목록이면 '받은 적 없음'으로 본다
    (투약 기록이 빈 목록일 때 안 받은 건지 기록이 없는 건지 모르는 문제, D 요청 2026-10-22를 의사 확정으로 푼다).
    전이성이 아닌 결정에서 이전 요법 칸이 비어 있는 것도 같다: 화면 1이 이전 요법이 없으면 그 칸을 '이전 요법 없음'으로
    잠그고 저장하지 않는다 (screen1 ROWS prior_regimens, drop_not_applicable)."""
    items = (confirmed_state or {}).get("items") or {}
    if not items:
        return patient_state
    conf = {}
    for field, (key, conv) in CONFIRMED_FIELDS.items():
        v = (items.get(key) or {}).get("confirmed")
        v = conv(v) if v not in (None, "unknown") else None
        if v is not None:
            conf[field] = v
    anthra = (items.get("anthracycline_cumulative") or {}).get("confirmed")
    if isinstance(anthra, dict):   # 의사가 확정한 anthracycline 누적 용량 (mg/m²)
        conf["anthracycline_cumulative"] = anthra
    regimens = (items.get("prior_regimens") or {}).get("confirmed")
    early = (items.get("setting.disease") or {}).get("confirmed") not in (None, "metastatic")
    if regimens == [] or (regimens is None and early):
        conf["no_prior_regimens"] = True
    return {**(patient_state or {}), "_confirmed": conf}


def _drug_classes():
    """{약 일반명: {약 이름, drug_class, drug_subclass}} (공용 사전)."""
    if not hasattr(_drug_classes, "cache"):
        table = {}
        with open(DRUG_CLASSES_CSV, encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                table[r["generic_name"].lower()] = {r["generic_name"].lower(), r.get("drug_class", "").lower(),
                                                    r.get("drug_subclass", "").lower()} - {""}
        _drug_classes.cache = table
    return _drug_classes.cache


def _has_drug(entry, name):
    """요법 한 줄에 약 이름이나 계열 이름(drug_class·drug_subclass)이 들어 있는지."""
    name = name.lower()
    return any(name in _drug_classes().get(d.lower(), {d.lower()}) for d in entry.get("drugs") or [])


def _entries(fields, of):
    """of.drugs(하나라도 든 요법)·of.setting으로 거른 treatment_history 줄."""
    rows = fields.get("treatment_history") or []
    of = of or {}
    if of.get("setting"):
        # D 조건 어휘도 고식은 palliative다 (D #148, 2026-11-11). 예전 metastatic → palliative 변환은 지웠다
        rows = [t for t in rows if t.get("setting") in of["setting"]]
    if of.get("drugs"):
        rows = [t for t in rows if any(_has_drug(t, d) for d in of["drugs"])]
    return rows


def _marker(record, name):
    return {r["marker"]: r["status"] for r in record.get("records") or []}.get(name)


def _gene_status(record, markers):
    """여러 레코드 중 하나라도 양성이면 positive, 모두 음성(VUS 포함)이면 negative, 그 밖은 None."""
    sts = [_marker(record, m) for m in markers]
    if "positive" in sts:
        return "positive"
    if sts and all(s in ("negative", "vus") for s in sts):
        return "negative"
    return None


def _bounds(value, order, generic):
    """병기 값 -> order 안의 (가장 낮은, 가장 높은) 위치. 하위 병기 없이 적힌 값(T1, III 등)은 범위가 된다."""
    if value in order:
        i = order.index(value)
        return i, i
    if value in generic:
        lo, hi = generic[value]
        return order.index(lo), order.index(hi)
    return None


def _compare_ranged(op, have, want, order, generic):
    """병기 비교. 환자 값이 범위라 조건과 걸치면 알 수 없음. 'III'는 IIIA~IIIC를 포함한다 (하위 병기는 주 병기로 비교)."""
    wants = want if op == "in" else [want]
    hb = _bounds(have, order, generic)
    if hb is None or any(_bounds(w, order, generic) is None for w in wants):
        return None
    if op in ("eq", "in"):
        results = []
        for w in wants:
            lo, hi = _bounds(w, order, generic)
            results.append(True if lo <= hb[0] and hb[1] <= hi else (False if hb[1] < lo or hb[0] > hi else None))
        return _or(results)
    lo, hi = _bounds(want, order, generic)
    edge = {"gte": lo, "gt": hi, "lte": hi, "lt": lo}.get(op)
    if edge is None:
        return None
    ok = [_compare(op, r, edge) for r in range(hb[0], hb[1] + 1)]
    return True if all(ok) else (False if not any(ok) else None)


T_GENERIC = {"T1": ("T1mi", "T1c"), "T4": ("T4a", "T4d")}
STAGE_ORDER = ["0", "IA", "IB", "IIA", "IIB", "IIIA", "IIIB", "IIIC", "IV"]
STAGE_GENERIC = {"I": ("IA", "IB"), "II": ("IIA", "IIB"), "III": ("IIIA", "IIIC")}


def _days_since(fields, of, end_value):
    """end_value(재발일·진행일 등) - 맞는 요법 중 마지막 종료일."""
    rows = _entries(fields, of)
    if not rows:
        return False
    ends = [t.get("end_day") for t in rows]
    if end_value is None or any(e is None for e in ends):
        return None
    return end_value - max(ends)


# D FIELDS 이름 -> (patient_state stage 칸, T 또는 N). 옛 t_stage·ln_status는 D가 없앴다 (2026-10-29)
STAGE_FIELDS = {"ct_stage": ("ctnm", "t"), "cn_status": ("ctnm", "n"),
                "pt_stage": ("ptnm", "t"), "pn_status": ("ptnm", "n")}


# 선행요법을 받은 환자의 보조 행에서 대신 읽을 yptnm 칸 (D 요청 2026-11-02, draft7 체크리스트 §4)
POST_NEO_FIELDS = {"pt_stage": "t", "pn_status": "n", "pathologic_size_mm": "residual_size_mm"}


def _had_neoadjuvant(fields):
    """선행요법을 받은 환자인지: yptnm이 있거나 treatment_history에 선행(neoadjuvant) 투약이 있으면 예."""
    if _present((fields.get("stage") or {}).get("yptnm")):
        return True
    return any(t.get("setting") == "neoadjuvant" for t in fields.get("treatment_history") or [])


def _duration_days(t, index_day):
    """투여일. duration_days가 없고 판정 기준일에 투약 중(ongoing true)이면 기준일 - 시작일 (D 요청 2026-11-02)."""
    if t.get("duration_days") is not None:
        return t["duration_days"]
    if t.get("ongoing") is True and index_day is not None and t.get("start_day") is not None \
            and index_day >= t["start_day"]:
        return index_day - t["start_day"]
    return None


def _n_status(n):
    """N 범주 -> positive / negative / None. 앞의 c·p를 떼고 N1·N2·N3(N1mi 포함)은 양성, N0(i-·i+·mol+ 포함)은 음성."""
    n = (n or "").lstrip("cp")
    if n.startswith(("N1", "N2", "N3")):
        return "positive"
    return "negative" if n.startswith("N0") else None


def _bsa(fields):
    """체표면적(m²), Mosteller 공식 √(키cm × 몸무게kg ÷ 3600) (D와 합의 2026-10-29). 키·몸무게가 없으면 None."""
    patient = fields.get("patient") or {}
    h, w = _present(patient.get("height_cm")), _present(patient.get("weight_kg"))
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (h, w)):
        return None
    return math.sqrt(h * w / 3600)


def _cumulative_mg_m2(fields, of):
    """of.drugs 약의 누적 용량(mg/m²). treatment_history[].doses[]의 total을 모두 더하고, mg이면 체표면적으로 나눈다
    (D FIELDS 2026-10-29). 그 약이 든 기록에 doses가 하나도 없으면 옛 anthracycline_drug_dose(mg/m²만)를 쓴다.
    일부 기록에만 doses가 있거나, 'No value'·다른 단위·키·몸무게 없음이면 알 수 없음."""
    drugs = [d.lower() for d in (of or {}).get("drugs") or []]
    rows = [t for t in fields.get("treatment_history") or [] if not drugs or any(d in drugs for d in t.get("drugs") or [])]
    with_doses = [t for t in rows if t.get("doses")]
    if not with_doses:
        items = [d for d in (fields.get("anthracycline_drug_dose") or {}).get("drugs") or []
                 if not drugs or d.get("drug") in drugs]
        totals = [d.get("total_dose") for d in items]
        if not items or any(not isinstance(x, dict) or x.get("unit") != "mg/m2" for x in totals):
            return None
        return sum(x["value"] for x in totals)
    if len(with_doses) < len(rows):
        return None
    total, bsa = 0.0, None
    for t in with_doses:
        for d in t["doses"]:
            if drugs and d.get("drug") not in drugs:
                continue
            x = d.get("total")
            if not isinstance(x, dict):
                return None
            if x.get("unit") == "mg/m2":
                total += x["value"]
            elif x.get("unit") == "mg":
                bsa = bsa or _bsa(fields)
                if bsa is None:
                    return None
                total += x["value"] / bsa
            else:
                return None
    return round(total, 1)


def _confirmed_cumulative(doses, of):
    """의사가 확정한 anthracycline 약별 누적 용량 {약: {value, unit mg/m2} | not_recorded}에서 of.drugs 약의 합 (mg/m²).
    of.drugs가 계열 이름(anthracycline)이면 모든 약. 맞는 약이 없으면 0, 기록 없음이 섞이면 알 수 없음."""
    wanted = {d.lower() for d in (of or {}).get("drugs") or []}
    rows = [v for drug, v in (doses or {}).items()
            if not wanted or drug in wanted or wanted & _drug_classes().get(drug, set())]
    if any(not isinstance(v, dict) or v.get("unit") != "mg/m2" for v in rows):
        return None
    return round(sum(v["value"] for v in rows), 1)


def _anthracycline_only(of):
    """of.drugs가 모두 anthracycline 약이나 계열 이름이면 예 (확정 anthracycline 누적 용량으로 판정할 수 있음)."""
    drugs = [d.lower() for d in (of or {}).get("drugs") or []]
    return bool(drugs) and all("anthracycline" in _drug_classes().get(d, {d}) for d in drugs)


def _bone_by_imaging(fields):
    """영상 소견(imaging_findings)에 확정(confirmed)된 뼈 전이가 있으면 True. 뼈가 의심으로만 적혔거나
    전이 부위 목록에만 있으면 영상 입증을 알 수 없어 None. 영상 소견과 전이 부위 어디에도 뼈가 없으면 False."""
    imaging = fields.get("imaging_findings")
    imaging = imaging if isinstance(imaging, list) else []
    bone = [i for i in imaging if "bone" in (i.get("sites") or [])]
    if any(i.get("certainty") == "confirmed" for i in bone):
        return True
    stage, recurrence = fields.get("stage") or {}, fields.get("recurrence") or {}
    lists = [s for s in (_present(stage.get("metastatic_sites")), _present(recurrence.get("metastatic_sites")))
             if isinstance(s, list)]
    if bone or any("bone" in s for s in lists):
        return None
    return False if (imaging or lists) else None


def _value(field, it, patient_state, record):
    """조건 항목의 field에 해당하는 환자 값. 판정할 수 없으면 None. 항목 자체를 바로 정할 수 있으면 bool."""
    fields = (patient_state or {}).get("fields") or {}
    stage, patient = fields.get("stage") or {}, fields.get("patient") or {}
    recurrence = fields.get("recurrence") or {}
    of = it.get("of")
    confirmed = (patient_state or {}).get("_confirmed") or {}
    if field in confirmed and field in CONFIRMED_FIELDS:   # 화면 1 의사 확정값이 먼저 (with_confirmed)
        return confirmed[field]
    if field == "cumulative_dose_mg_m2" and "anthracycline_cumulative" in confirmed and _anthracycline_only(of):
        return _confirmed_cumulative(confirmed["anthracycline_cumulative"], of)
    if field in ("her2", "er", "pr"):
        s = _marker(record, field.upper())
        return s if s in JUDGED else None
    if field == "hr":
        sub = record.get("subtype")
        return {"HR+/HER2-": "positive", "HR+/HER2+": "positive", "HR-/HER2+": "negative",
                "TNBC": "negative"}.get(sub)
    if field == "subtype":
        return record.get("subtype") if record.get("subtype") not in (None, "unknown") else None
    if field in ("pik3ca", "akt1", "pten"):
        s = _marker(record, field.upper())
        return "negative" if s == "vus" else (s if s in ("positive", "negative") else None)
    if field in ("gbrca", "sbrca"):
        prefix = field[0]
        return _gene_status(record, [f"{prefix}BRCA1", f"{prefix}BRCA2"])
    if field == "disease":
        d = (record.get("setting") or {}).get("disease")
        return d if d not in (None, "unknown") else None
    if field == "menopause":   # indeterminate(판단 불가)는 알 수 없음 (D 요청 2026-10-22)
        v = _present(patient.get("menopausal_status"))
        return None if v == "indeterminate" else v
    if field == "recurrence_operable":   # D FIELDS: 재발 후 수술 yes + 의도 curative면 yes, 그 밖은 알 수 없음
        surgery = _present(recurrence.get("surgery"))
        # 수술함(yes)·수술 예정(planned) 모두 의도가 curative일 때만 절제 가능 (D #184, 2026-12-01).
        # 고식 목적 부분 절제 예정은 '절제 불가능한 국소재발성' 행에서 불충족으로 판정하지 않는다
        curative = surgery in ("yes", "planned") and _present(recurrence.get("surgery_intent")) == "curative"
        return "yes" if curative else None
    if field == "sex":
        return _present(patient.get("gender"))
    if field == "age":
        return _present(patient.get("age"))
    at_index = fields.get("at_index") or {}   # 판정 기준일 시점 값 (A가 계산, D FIELDS)
    if field == "age_at_index":
        return at_index.get("age") if isinstance(at_index.get("age"), int) else None
    if field == "recent_therapy_28d":
        status = (at_index.get("recent_therapy_28d") or {}).get("status")
        return status if status in ("yes", "no") else None
    if field == "recurrence":
        s = _present(recurrence.get("status"))
        return None if s in (None, "unknown") else s
    if field == "operable":
        # 진단 시 원발 병변 값(A #185)이라 재발이 없을 때만 쓴다. 공고의 '절제 불가능'은 투여 시점 병변 기준이므로
        # 재발 환자는 알 수 없음으로 두고 재발 병소는 recurrence_operable로 본다 (D #194, 2026-12-02)
        if _has_recurrence(patient_state):
            return None
        v = _present(stage.get("operable"))
        return v if v in ("yes", "no") else None
    # 치료 시기별 병기 (D 2026-10-29, draft7 체크리스트 §4): 선행요법 행은 임상(c), 수술후보조 행은 병리(p).
    # 선행요법을 받은 환자의 보조 행은 pT·pN·병리 크기 대신 yptnm(t, n, residual_size_mm)을 읽는다 (D 요청 2026-11-02).
    # 그 시기의 칸이 비면 다른 병기로 대신하지 않고 알 수 없음
    post_neo = field in POST_NEO_FIELDS and _had_neoadjuvant(fields)
    if post_neo:
        yp = _present(stage.get("yptnm")) or {}
        value = yp.get(POST_NEO_FIELDS[field])
        if field == "pn_status":
            return _n_status(value)
        if field == "pathologic_size_mm":
            return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return value
    if field in STAGE_FIELDS:
        kind, part = STAGE_FIELDS[field]
        value = (_present(stage.get(kind)) or {}).get(part)
        return _n_status(value) if part == "n" else value
    if field in ("clinical_size_mm", "pathologic_size_mm"):   # mm 그대로 (T 범주로 바꾸지 않는다)
        v = _present(stage.get(field))
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    if field == "stage_group":
        return _present(stage.get("group"))
    if field == "positive_ln_count":
        v = (_present(stage.get("positive_ln_count")) or {}).get("positive")
        return v if isinstance(v, int) else None
    if field == "grade":
        return _present((fields.get("diagnosis") or {}).get("grade"))
    if field == "pcr":
        return _present((fields.get("neoadjuvant_response") or {}).get("pcr"))
    if field == "pdl1_22c3_cps":
        v = _present((fields.get("receptors") or {}).get("pdl1")) or {}
        return v.get("score") if v.get("assay") == "22C3" and v.get("score_type") == "CPS" else None
    if field == "bone_metastasis":   # "영상으로 골전이 입증" (draft7 체크리스트 §1.2, 2026-10-29)
        return _bone_by_imaging(fields)
    if field in ("palliative_endocrine_lines", "palliative_chemo_lines"):
        key = "endocrine_line" if "endocrine" in field else "chemo_line"
        rows = fields.get("treatment_history")
        return None if rows is None else max([t.get(key) or 0 for t in rows] or [0])
    if field == "days_end_to_recurrence":
        return _days_since(fields, of, _present(recurrence.get("recurrence_day")))
    if field == "days_end_to_metastasis":   # D FIELDS: 종료일부터 전이 기준일까지 (A의 DEEM-ENDO-ADJ-1Y와 같은 기준)
        return _days_since(fields, of, _present(recurrence.get("metastasis_day")))
    if field == "days_end_to_progression":
        rows = _entries(fields, of)
        if not rows:
            return False
        last = max(rows, key=lambda t: t.get("end_day") if t.get("end_day") is not None else -10**9)
        if last.get("progression_day") is None or last.get("end_day") is None:
            return None
        return last["progression_day"] - last["end_day"]
    if field == "days_since_last_dose":
        return _days_since(fields, of, (patient_state or {}).get("index_day"))
    if field == "treatment_years":
        # '투여기간: 5년' 같은 상한. 그 약을 받은 적이 없으면 지금까지 0년 (cycles_total과 같은 규칙, 2026-12-02).
        # of가 없는 항목은 그 급여 행의 약으로 본다 (_fill_row_drugs). 투약 이력 칸 자체가 없을 때만 알 수 없음
        if fields.get("treatment_history") is None:
            return None
        rows = _entries(fields, of)
        if not rows:
            return 0
        days = [_duration_days(t, (patient_state or {}).get("index_day")) for t in rows]
        if any(d is None for d in days):
            return None
        return sum(days) / 365
    if field == "cycles_total":
        # 그 약을 받은 적이 없으면 지금까지 0주기 ('투여주기: 14주기 이하'를 처음 쓰는 약도 충족. 2026-12-01, VC-0105
        # T-DM1 adj-r25가 이력이 없어 알 수 없음이던 것). 투약 이력 칸 자체가 없을 때만 알 수 없음
        if fields.get("treatment_history") is None:
            return None
        rows = _entries(fields, of)
        if not rows:
            return 0
        if any(not t.get("cycles") for t in rows):
            return None
        return sum(t["cycles"]["value"] for t in rows)
    if field == "cumulative_dose_mg_m2":
        return _cumulative_mg_m2(fields, of)
    if field in YES_NO_FIELDS:   # 심장 병력·종격동 방사선 (2026-10-22 칸 추가, draft7 체크리스트 §1.2). 기록 없음은 알 수 없음
        return {"yes": True, "no": False}.get(_present(patient.get(field)))
    return None   # 환자 JSON에 칸이 없는 조건


def _compare(op, have, want):
    if have is None:
        return None
    if op == "eq":
        return have == want
    if op == "in":
        return have in want
    if op == "exists":
        return bool(have) == bool(want)
    if not isinstance(have, (int, float)) or isinstance(have, bool):
        return None
    return {"gt": have > want, "gte": have >= want, "lt": have < want, "lte": have <= want}.get(op)


def evaluate_item(it, patient_state, record):
    """조건 항목 하나 -> True / False / None. unless가 있으면 항목이 실패해도 unless를 만족하면 통과."""
    result = _evaluate_one(it, patient_state, record)
    if result is not True and it.get("unless"):
        u = _evaluate_one(it["unless"], patient_state, record)
        if u is True:
            return True
        if result is False and u is None:
            return None
    return result


def _evaluate_one(it, patient_state, record):
    field, op, want = it.get("field"), it.get("op"), it.get("value")
    fields = (patient_state or {}).get("fields") or {}
    if field in ("prior_drugs", "prior_failed"):
        rows = _entries(fields, {"setting": (it.get("of") or {}).get("setting")})
        if fields.get("treatment_history") is None:
            return None
        wants = want if isinstance(want, list) else [want]
        if field == "prior_failed":
            found = []
            for w in wants:
                hits = [t for t in rows if _has_drug(t, w)]
                failed = [t for t in hits if t.get("stop_reason") == "progression" or t.get("best_response") == "PD"]
                unclear = [t for t in hits if t.get("stop_reason") is None and t.get("best_response") in (None, "unknown")]
                found.append(True if failed else (None if unclear else False))
            return _and(found)
        has = [any(_has_drug(t, w) for t in rows) for w in wants]
        if op == "contains":
            return all(has)
        if op == "not_contains":   # 투약 기록이 빈 목록이면 안 받은 건지 기록이 없는 건지 몰라 알 수 없음 (D 요청 2026-10-22).
            # 의사가 화면 1에서 '이전 요법 없음'으로 확정했으면 받은 적 없음 (with_confirmed, 2026-12-02)
            known_none = ((patient_state or {}).get("_confirmed") or {}).get("no_prior_regimens")
            return None if not fields.get("treatment_history") and not known_none else not any(has)
        return None
    have = _value(field, it, patient_state, record)
    if isinstance(have, bool) and field not in BOOL_FIELDS:
        return have      # 맞는 요법이 없어 항목을 바로 정한 경우 (False)
    if field in ("ct_stage", "pt_stage"):
        return None if have is None else _compare_ranged(op, have, want, T_ORDER, T_GENERIC)
    if field == "stage_group":
        return None if have is None else _compare_ranged(op, have, want, STAGE_ORDER, STAGE_GENERIC)
    return _compare(op, have, want)


def _line_rule(cond, patient_state):
    """line_rule {stage, line}: 이번에 줄 치료의 차수(이미 받은 고식적 차수 + 1)가 공고 투여단계에 맞는지.
    공고가 선행·보조요법을 1회로 간주하면(counts_as_prior_line) 그 행의 간주 규칙에 맞는 deemed_lines만 본다
    (handoff_to_B.md §6.3a "행마다 맞는 규칙을 골라"). 규칙을 못 맞추면 알 수 없음.
    DEEM-ENDO-ADJ-1Y(보조 내분비 1년 이내 진행)는 공고 원문에 그 문구가 있는 행에만 D가 rule_id로 넣는다.
    문구 없는 내분비 "2차 이상" 행에는 적용하지 않는다 (D 확인 2026-10-22)."""
    rule = cond.get("line_rule") or {}
    if not rule.get("line") or rule.get("stage") not in LINE_STAGE_COUNT:
        return True
    fields = (patient_state or {}).get("fields") or {}
    rows = fields.get("treatment_history")
    if rows is None:
        return None
    given = max([t.get(LINE_STAGE_COUNT[rule["stage"]]) or 0 for t in rows] or [0])
    lo, hi = LINE_RULE_MIN[rule["line"]]
    fits = lambda n: n >= lo and (hi is None or n <= hi)
    if fits(given + 1):
        return True
    if cond.get("counts_as_prior_line") and fits(given + 2):
        rule_ids = [_deem_rule(e) for e in cond.get("counts_as_prior_line") or []]
        status = {d.get("rule_id"): d.get("status") for d in fields.get("deemed_lines") or []}
        statuses = [status.get(r) if r else None for r in rule_ids]
        if "met" in statuses:
            return True
        if any(st in (None, "unknown") for st in statuses):
            return None
    return False


def evaluate_conditions(cond, patient_state, record):
    """급여 행 하나의 조건 -> {"status": met|not_met|unknown, "failed": [문장], "unknown": [문장]}."""
    failed, unknown = [], []

    def note(it, v):
        if v is False:
            failed.append(it.get("text") or it.get("field"))
        elif v is None:
            unknown.append(it.get("text") or it.get("field"))
        return v

    all_of = _and(note(it, evaluate_item(it, patient_state, record)) for it in cond.get("all_of") or [])
    stage = _and(note(it, evaluate_item(it, patient_state, record)) for it in cond.get("stage_rules") or [])
    groups = []
    for g in cond.get("any_of") or []:
        vals = [evaluate_item(it, patient_state, record) for it in g.get("items") or []]
        v = _or(vals)
        groups.append(note({"text": g.get("text")}, v))
    any_of = _and(groups)
    if any_of is not True and cond.get("any_of_exceptions"):
        exc = _or(_and(_exception_item(it, patient_state, record) for it in e.get("all_of") or [])
                  for e in cond["any_of_exceptions"])
        if exc is True:
            any_of = True
            failed[:] = [f for f in failed if f not in [g.get("text") for g in cond.get("any_of") or []]]
            unknown[:] = [u for u in unknown if u not in [g.get("text") for g in cond.get("any_of") or []]]
        elif exc is None and any_of is False:
            any_of = None
    line = _line_rule(cond, patient_state)
    if line is not True:
        (failed if line is False else unknown).append(f"투여단계 {(cond.get('line_rule') or {}).get('line')}")
    total = _and([all_of, stage, any_of, line])
    # 팀이 해석을 정한 human_review 구절은 판정한다 (HUMAN_REVIEW_RULES). 나머지 구절은 아래처럼 알 수 없음
    judged = [r for h in cond.get("human_review") or [] if (r := _human_review_rule(h))]
    if judged:
        total = _and([total] + [note({"text": why}, fn(patient_state, record)) for fn, why in judged])
    # human_review·unmapped에 글이 남으면 다른 항목을 다 만족해도 충족이 아니라 알 수 없음 (설계 §9.4, D 요청 2026-11-02).
    # 공고 원문 구절이라 개수만 적는다
    # 공고·허가에 정의가 없어 D가 unmapped로 둔 문구 중 확인 기준이 사전(unmapped_checks.csv)에 있는 것은 그 기준을 적는다
    # (2026-12-02, #184 팀 결정 3번·D #188: ribociclib 보조요법 '재발 위험이 높은' → NATALEE 확인 기준)
    named = [c for u in cond.get("unmapped") or [] if (c := _unmapped_check(u))]
    left = len(cond.get("human_review") or []) + len(cond.get("unmapped") or []) - len(named) - len(judged)
    was_met = total is True
    if (left or named) and was_met:
        total = None
    if named and total is not False:
        unknown.extend(dict.fromkeys(named))
    if left and was_met:
        unknown.append(f"판정하지 못한 조건 {left}개 (사람 확인 필요)")
    return {"status": {True: "met", False: "not_met", None: "unknown"}[total], "failed": failed, "unknown": unknown}


# 확정 판정(충족·불충족)에 붙이는 표시. D가 131행을 검수했지만 의료진 검토는 이 프로젝트에서 할 수 없다 (한계, 2026-11-04)
REVIEW_NOTE = "D 검수 조건, 의료진 검토 전"


def _fill_row_drugs(cond, drugs):
    """of가 없는 투여기간(treatment_years) 항목은 그 급여 행의 약 투여기간으로 본다 (예: anastrozole 행의 '투여기간: 5년').
    of가 없으면 모든 투약 기간을 더하던 것 (2026-12-02). 조건 사본을 돌려준다."""
    if not drugs:
        return cond

    def fix(it):
        return {**it, "of": {"drugs": list(drugs)}} if it.get("field") == "treatment_years" and not it.get("of") else it
    out = dict(cond)
    for key in ("all_of", "stage_rules"):
        if cond.get(key):
            out[key] = [fix(it) for it in cond[key]]
    if cond.get("any_of"):
        out["any_of"] = [{**g, "items": [fix(it) for it in g.get("items") or []]} for g in cond["any_of"]]
    if cond.get("any_of_exceptions"):
        out["any_of_exceptions"] = [{**e, "all_of": [fix(it) for it in e.get("all_of") or []]}
                                    for e in cond["any_of_exceptions"]]
    return out


def make_conditions_checker(confirmed_state, conditions_reviewed=True):
    """화면 1 확정값만으로 판정하는 conditions_checker (patient_state·B assess 결과를 받지 않음, 2026-12-03·07).
    판정 규칙은 state_conditions_checker와 같다."""
    from .confirmed_input import inputs
    state, record = inputs(confirmed_state)
    return state_conditions_checker(state, record, conditions_reviewed, confirmed_state)


def state_conditions_checker(patient_state, record, conditions_reviewed=True, confirmed_state=None):
    """patient_state 모양의 상태로 판정하는 conditions_checker. (option, 시행 중인 급여 청크 목록) -> {status, reason}.
    D가 급여 조건 131행 검수를 마쳐(2026-11-04) 기본값은 확정 판정(conditions_reviewed=True)이다. 의료진 검토는 할 수 없어
    확정 판정의 이유 끝에 REVIEW_NOTE를 붙인다 (B 결정, 사용자 확인 2026-11-04). conditions_reviewed=False면 충족이든
    불충족이든 확정하지 않고 unknown(급여(조건 확인 필요))으로 돌려준다.
    confirmed_state(화면 1 확정)를 주면 CONFIRMED_FIELDS 칸과 '이전 요법 없음'은 의사 확정값으로 판정한다 (with_confirmed).
    화면 2는 make_conditions_checker(확정값만)를 쓴다. 이 함수는 상태를 직접 만들어 규칙을 시험할 때 쓴다."""
    patient_state = with_confirmed(patient_state, confirmed_state)

    def check(option, chunks):
        results = []
        for c in chunks:
            cond = (c.get("reimbursement") or {}).get("conditions")
            if cond:
                cond = _fill_row_drugs(cond, c.get("drugs"))
                results.append((c["chunk_id"], evaluate_conditions(cond, patient_state, record)))
        if not results:
            return {"status": "unknown", "reason": "급여 청크에 투여 조건 없음"}
        met = [cid for cid, r in results if r["status"] == "met"]
        if met:
            reason = f"조건 충족 ({', '.join(met)})"
            if not conditions_reviewed:
                return {"status": "unknown", "reason": reason + ", 조건 사람 검수 전"}
            return {"status": "met", "reason": f"{reason}, {REVIEW_NOTE}"}
        unk = [(cid, r) for cid, r in results if r["status"] == "unknown"]
        if unk:
            return {"status": "unknown", "reason": "; ".join(f"{cid} 확인 필요: {', '.join(r['unknown'])}" for cid, r in unk)}
        reason = "; ".join(f"{cid} 불충족: {', '.join(r['failed'])}" for cid, r in results)
        if not conditions_reviewed:
            return {"status": "unknown", "reason": reason + ", 조건 사람 검수 전"}
        return {"status": "not_met", "reason": f"{reason} ({REVIEW_NOTE})"}
    return check

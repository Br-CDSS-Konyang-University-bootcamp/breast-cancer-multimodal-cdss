# tests/recommend/test_conditions_eval.py
# 급여 조건 판정기: D 조건 형식(schemas/chunk.json, src/reimbursement/schema_proposal.md "읽는 법")을 가짜 조건으로 시험한다.
# 조건 text는 모두 지어낸 테스트 문장이다 (심평원 공고 원문을 옮기지 않는다).
from src.recommend.conditions_eval import evaluate_conditions, evaluate_item, state_conditions_checker
from src.recommend.postprocess import postprocess


def item(field, op, value, **kw):
    return {"id": f"{field}-{op}", "field": field, "op": op, "value": value, "text": f"{field} {op} {value}", **kw}


def cond(all_of=(), any_of=(), exceptions=(), line_rule=None, prior=()):
    return {"all_of": list(all_of), "any_of": list(any_of), "any_of_exceptions": list(exceptions), "stage_rules": [],
            "counts_as_prior_line": list(prior), "notes": [], "human_review": [], "unmapped": [],
            "line_rule": line_rule}


def record(subtype="HR+/HER2-", disease="metastatic", **statuses):
    return {"subtype": subtype, "setting": {"disease": disease, "line": "2L"},
            "records": [{"marker": m, "status": s} for m, s in statuses.items()]}


def present(v):
    return {"status": "present", "value": v}


def patient(**fields):
    base = {"patient": {"menopausal_status": present("postmenopausal"), "gender": present("FEMALE")},
            "stage": {"group": present("IIIA"), "ptnm": present({"t": "T2", "n": "N1a", "m": "M0"})},
            "recurrence": {"status": present("distant"), "recurrence_day": present(900), "metastasis_day": present(900),
                           "metastatic_sites": present(["bone"])},
            "treatment_history": [
                {"drugs": ["letrozole"], "setting": "adjuvant", "start_day": 100, "end_day": 700,
                 "endocrine_line": None, "chemo_line": None, "stop_reason": None, "best_response": "unknown"},
                {"drugs": ["letrozole", "palbociclib"], "setting": "palliative", "start_day": 920, "end_day": 1300,
                 "endocrine_line": 1, "chemo_line": None, "stop_reason": "progression", "best_response": "PD"}]}
    base.update(fields)
    return {"fields": base, "index_day": 1400}


def ev(c, rec=None, ps=None):
    return evaluate_conditions(c, ps or patient(), rec or record(PIK3CA="positive", HER2="low"))["status"]


def test_biomarker_values():
    assert ev(cond([item("pik3ca", "eq", "positive")])) == "met"
    assert ev(cond([item("pik3ca", "eq", "positive")]), record(PIK3CA="not_done")) == "unknown"   # 급여 아님이 아니라 검사 필요
    assert ev(cond([item("pik3ca", "eq", "positive")]), record(PIK3CA="vus")) == "not_met"        # VUS는 음성 처리
    assert ev(cond([item("pik3ca", "eq", "positive")]), record(PIK3CA="retest_needed")) == "unknown"
    assert ev(cond([item("her2", "in", ["negative", "low", "ultralow"])])) == "met"               # HER2 음성 = 저발현 포함
    assert ev(cond([item("hr", "eq", "positive")])) == "met"
    assert ev(cond([item("gbrca", "eq", "positive")]), record(sBRCA1="positive")) == "unknown"    # gBRCA 줄이 없으면 알 수 없음


def test_patient_values_and_missing_fields():
    assert ev(cond([item("menopause", "eq", "postmenopausal")])) == "met"
    assert ev(cond([item("disease", "eq", "metastatic")])) == "met"
    assert ev(cond([item("recurrence_operable", "eq", "no")])) == "unknown"                       # 환자 JSON에 칸 없음
    assert ev(cond([item("cardiac_history", "eq", True)])) == "unknown"
    assert ev(cond([item("bone_metastasis", "eq", True)])) == "unknown"   # 전이 부위에 뼈만 있고 영상 소견 없음
    assert ev(cond([item("pn_status", "eq", "positive")])) == "met"


def test_stage_comparisons():
    assert ev(cond([item("stage_group", "eq", "III")])) == "met"                                  # III는 IIIA~IIIC 포함
    assert ev(cond([item("stage_group", "gte", "IIIB")])) == "not_met"
    assert ev(cond([item("stage_group", "gte", "IIIA")])) == "met"
    ps = patient(stage={"group": present("III"), "ptnm": present({"t": "T1", "n": "N0", "m": "M0"})})
    assert ev(cond([item("stage_group", "gte", "IIIB")]), ps=ps) == "unknown"                     # 주 병기만 있으면 알 수 없음
    assert ev(cond([item("pt_stage", "gte", "T1c")]), ps=ps) == "unknown"                          # T1은 T1a~c 범위
    assert ev(cond([item("pt_stage", "gte", "T2")]), ps=ps) == "not_met"
    assert ev(cond([item("pt_stage", "gte", "T2")])) == "met"


def test_any_of_exceptions_and_unless():
    # '전이성 또는 절제 불가능한 국소진행성': any_of에 전이성, 예외에 국소진행성 + 절제 불가
    c = cond(any_of=[{"text": "전이성", "items": [item("disease", "eq", "metastatic")]}],
             exceptions=[{"text": "절제 불가 국소진행성", "all_of": [item("disease", "eq", "locally_advanced"),
                                                               item("operable", "eq", "no")]}])
    assert ev(c) == "met"
    la = record(disease="locally_advanced", PIK3CA="positive")
    no_rec = lambda op: patient(recurrence={"status": present("none")}, stage={"operable": present(op)})
    assert ev(c, la, no_rec("no")) == "met"                                                      # 예외로 통과
    assert ev(c, la, no_rec("yes")) == "not_met"
    # unless: 항목이 실패해도 unless를 만족하면 통과
    it = item("prior_drugs", "not_contains", ["letrozole"], unless=item("days_end_to_recurrence", "gt", 100,
                                                                         of={"setting": ["adjuvant"]}))
    assert evaluate_item(it, patient(), record()) is True                                        # 900 - 700 = 200 > 100


def test_operable_only_without_recurrence_d194():
    """D #194: operable(진단 시 원발)은 재발이 없을 때만 쓰고, 예외의 '국소진행성'은 재발 환자에게 적용하지 않는다."""
    op_no = cond([item("operable", "eq", "no")])
    assert ev(op_no, ps=patient(stage={"operable": present("no")})) == "unknown"                 # 원격 재발: 진단 시 값 안 씀
    assert ev(op_no, ps=patient(recurrence={"status": present("none")}, stage={"operable": present("no")})) == "met"
    la = record(disease="locally_advanced", HER2="positive")
    loc = patient(recurrence={"status": present("locoregional")}, stage={"operable": present("no")})
    # r21 꼴: 전이성, 예외 '절제 불가능한 국소진행성' -> 국소 재발 환자는 예외가 거짓이라 불충족 (조건 확인 필요가 아님)
    r21 = cond(any_of=[{"text": "전이성", "items": [item("disease", "eq", "metastatic")]}],
               exceptions=[{"text": "절제 불가 국소진행성", "all_of": [item("disease", "eq", "locally_advanced"),
                                                                 item("operable", "eq", "no")]}])
    assert ev(r21, la, loc) == "not_met"
    # r22 꼴: 절제 불가능(원발) / 절제 불가능(재발 병소) / 전이성 중 하나 -> 재발 병소 수술 기록이 없으면 알 수 없음
    r22 = cond(any_of=[{"text": "절제 불가 또는 전이성", "items": [item("operable", "eq", "no"),
                                                              item("recurrence_operable", "eq", "no"),
                                                              item("disease", "eq", "metastatic")]}])
    assert ev(r22, la, loc) == "unknown"                                                         # 전에는 진단 시 값으로 met


def test_prior_drugs_and_failed():
    assert ev(cond([item("prior_drugs", "contains", ["CDK4/6_inhibitor"], of={"setting": ["palliative"]})])) == "met"
    assert ev(cond([item("prior_drugs", "not_contains", ["fulvestrant"])])) == "met"
    assert ev(cond([item("prior_failed", "contains", ["AI_nonsteroidal"])])) == "met"             # letrozole 진행
    assert ev(cond([item("prior_failed", "contains", ["taxane"])])) == "not_met"


def test_line_rule():
    assert ev(cond(line_rule={"stage": "palliative_endocrine", "line": "2차 이상"})) == "met"      # 내분비 1차 받음 → 2차
    assert ev(cond(line_rule={"stage": "palliative_endocrine", "line": "1차"})) == "not_met"
    assert ev(cond(line_rule={"stage": "palliative_chemo", "line": "1차"})) == "met"               # 항암은 따로 셈
    deemed = patient(deemed_lines=[{"rule_id": "DEEM-ANTHRA-TAXANE", "category": "chemo", "status": "met"}])
    c = cond(line_rule={"stage": "palliative_chemo", "line": "2차 이상"}, prior=[{"text": "간주", "setting": ["adjuvant"],
                                                                               "drugs": ["anthracycline", "taxane"]}])
    assert ev(c) == "unknown"                                                                     # deemed_lines 없음
    assert ev(c, ps=deemed) == "met"
    other = patient(deemed_lines=[{"rule_id": "DEEM-ANTHRA-TAXANE", "category": "chemo", "status": "not_met"},
                                  {"rule_id": "DEEM-SG-1Y", "category": "chemo", "status": "met"}])
    assert ev(c, ps=other) == "not_met"                                                           # 다른 규칙 met은 안 셈
    sg = cond(line_rule={"stage": "palliative_chemo", "line": "2차 이상"},
              prior=[{"text": "1년 이내", "setting": ["adjuvant"], "drugs": [], "within_days": 365}])
    assert ev(sg, ps=other) == "met"


def test_checker_in_postprocess():
    rchunk = {"chunk_id": "r1", "doc_type": "reimbursement", "source": "HIRA-booklet", "drugs": ["capivasertib"],
              "reimbursement": {"source_type": "baseline", "notice_no": "x", "effective_from": "2026-10-01",
                                "conditions": cond([item("pik3ca", "eq", "positive")])}}
    g = {"chunk_id": "g1", "source": "ESMO-MBC", "drugs": ["capivasertib"], "text": "capivasertib"}
    opt = {"therapy": "capivasertib", "drugs": ["capivasertib"], "rationale": "권고 [g1].", "citations": ["g1"],
           "reimbursement": "covered", "reimbursement_reason": "", "reimbursement_citations": ["r1"]}
    from datetime import date
    def run(rec, reviewed, chunk=rchunk):
        chk = state_conditions_checker(patient(), rec, conditions_reviewed=reviewed)
        out, _ = postprocess({"options": [dict(opt)]}, rec, [g], [chunk], date(2026, 10, 21), chk)
        return out["options"][0]["reimbursement"] if out["options"] else None
    assert run(record(PIK3CA="positive"), reviewed=False) == "covered_conditions_unverified"      # 사람 검수 전
    assert run(record(PIK3CA="positive"), reviewed=True) == "covered"
    assert run(record(PIK3CA="not_done", AKT1="not_done", PTEN="not_done"), reviewed=True) is None  # 검사 권고로 바뀜
    assert run(record(PIK3CA="vus", AKT1="negative", PTEN="negative"), reviewed=True) is None
    first_line = {**rchunk, "reimbursement": {**rchunk["reimbursement"],
                  "conditions": cond(line_rule={"stage": "palliative_endocrine", "line": "1차"})}}
    assert run(record(PIK3CA="positive"), reviewed=True, chunk=first_line) == "no_criteria"       # 검수 후 불충족
    assert run(record(PIK3CA="positive"), reviewed=False, chunk=first_line) == "covered_conditions_unverified"


def test_endocrine_adjuvant_relapse_counts_as_first_line():
    """VC-0103: 보조 anastrozole 중 전이 (전이 후 투약 없음). 공고에 보조요법 1년 이내 진행을 인정하는 문구가 있는 행에만
    D가 counts_as_prior_line + rule_id: DEEM-ENDO-ADJ-1Y를 넣는다 (A 기대값: fulvestrant + CDK4/6 급여, D 확인 2026-10-22).
    문구 없는 내분비 "2차 이상" 행에는 적용하지 않는다."""
    adj = {"drugs": ["anastrozole"], "setting": "adjuvant", "start_day": 40, "end_day": 765,
           "endocrine_line": None, "chemo_line": None, "stop_reason": "progression", "best_response": "PD"}
    def vc(status):
        return patient(recurrence={"status": present("distant"), "recurrence_day": present(760),
                                   "metastasis_day": present(760)}, treatment_history=[adj],
                       deemed_lines=[{"rule_id": "DEEM-ENDO-ADJ-1Y", "category": "endocrine", "status": status}])
    deem = [{"text": "TEST (made up): 보조 내분비 1년 이내 진행 간주", "setting": ["adjuvant"], "drugs": [], "rule_id": "DEEM-ENDO-ADJ-1Y"}]
    c = cond(any_of=[{"text": "내분비요법 후 진행", "items": [
        item("days_end_to_metastasis", "lte", 365, of={"drugs": ["AI_nonsteroidal"], "setting": ["adjuvant"]}),
        item("days_end_to_progression", "lte", 30, of={"setting": ["palliative"]})]}],
        line_rule={"stage": "palliative_endocrine", "line": "2차 이상"}, prior=deem)
    assert ev(c, ps=vc("met")) == "met"
    assert ev(c, ps=vc("not_met")) == "not_met"
    assert ev(c, ps=vc("unknown")) == "unknown"
    plain = cond(line_rule={"stage": "palliative_endocrine", "line": "2차 이상"})       # 문구 없는 행 (3다 연번 1~3 등)
    assert ev(plain, ps=vc("met")) == "not_met"
    assert evaluate_item(item("days_end_to_metastasis", "lte", 365, of={"setting": ["adjuvant"]}),
                         vc("met"), record()) is True                     # 765 - 760 = 투여 중 전이
    assert evaluate_item(item("days_end_to_recurrence", "gt", 365, of={"setting": ["adjuvant"]}),
                         vc("met"), record()) is False                    # recurrence_day는 {status, value} 칸


def test_counts_as_prior_line_rule_id_used_as_is():
    """D가 counts_as_prior_line에 rule_id를 적으면 대응표 대신 그 규칙을 본다 (D 요청 2026-10-22)."""
    ps = patient(deemed_lines=[{"rule_id": "DEEM-HER2ADC-6M", "category": "chemo", "status": "met"},
                               {"rule_id": "DEEM-ANTHRA-TAXANE", "category": "chemo", "status": "not_met"}])
    c = cond(line_rule={"stage": "palliative_chemo", "line": "2차 이상"},
             prior=[{"text": "보조요법 6개월 이내 재발", "setting": ["adjuvant"], "drugs": ["trastuzumab"],
                     "rule_id": "DEEM-HER2ADC-6M"}])
    assert ev(c, ps=ps) == "met"
    c_other = cond(line_rule={"stage": "palliative_chemo", "line": "2차 이상"},
                   prior=[{"text": "간주", "setting": ["adjuvant"], "drugs": [], "rule_id": "DEEM-ANTHRA-TAXANE"}])
    assert ev(c_other, ps=ps) == "not_met"


def test_at_index_fields():
    """판정 기준일 나이·최근 4주 투여 (patient_state.fields.at_index, A가 계산)."""
    ps = patient(at_index={"age": 72, "recent_therapy_28d": {"status": "yes", "basis": "", "regimen_refs": [0],
                                                            "gap_days": 10}})
    assert ev(cond([item("age_at_index", "gte", 70)]), ps=ps) == "met"
    assert ev(cond([item("age_at_index", "lt", 65)]), ps=ps) == "not_met"
    assert ev(cond([item("recent_therapy_28d", "eq", "yes")]), ps=ps) == "met"
    unknown = patient(at_index={"age": None, "recent_therapy_28d": {"status": "unknown", "basis": "",
                                                                     "regimen_refs": [], "gap_days": None}})
    assert ev(cond([item("age_at_index", "gte", 19)]), ps=unknown) == "unknown"
    assert ev(cond([item("recent_therapy_28d", "eq", "yes")]), ps=unknown) == "unknown"
    assert ev(cond([item("recent_therapy_28d", "eq", "yes")])) == "unknown"                       # at_index 칸 없음


def test_d_requests_2026_10_22():
    """D 요청: 재발 병소 절제(recurrence_operable), 폐경 indeterminate, 빈 투약 기록의 not_contains."""
    rec = lambda surgery, intent: patient(recurrence={"status": present("locoregional"), "surgery": present(surgery),
                                                      "surgery_intent": present(intent)})
    assert ev(cond([item("recurrence_operable", "eq", "yes")]), ps=rec("yes", "curative")) == "met"
    assert ev(cond([item("recurrence_operable", "eq", "no")]), ps=rec("yes", "curative")) == "not_met"
    assert ev(cond([item("recurrence_operable", "eq", "no")]), ps=rec("no", "unknown")) == "unknown"
    assert ev(cond([item("recurrence_operable", "eq", "yes")]), ps=rec("yes", "palliative")) == "unknown"
    # 수술 예정도 의도가 curative일 때만 절제 가능 (D #184, 2026-12-01). 의도를 모르거나 고식이면 알 수 없음
    assert ev(cond([item("recurrence_operable", "eq", "no")]), ps=rec("planned", "curative")) == "not_met"
    assert ev(cond([item("recurrence_operable", "eq", "no")]), ps=rec("planned", "unknown")) == "unknown"
    assert ev(cond([item("recurrence_operable", "eq", "no")]), ps=rec("planned", "palliative")) == "unknown"
    indet = patient(patient={"menopausal_status": present("indeterminate"), "gender": present("FEMALE")})
    assert ev(cond([item("menopause", "eq", "postmenopausal")]), ps=indet) == "unknown"
    empty = patient(treatment_history=[])
    assert ev(cond([item("prior_drugs", "not_contains", ["letrozole"])]), ps=empty) == "unknown"
    assert ev(cond([item("prior_drugs", "not_contains", ["tamoxifen"])])) == "met"                # 기록이 있으면 판정


def test_cardiac_and_mediastinal_fields():
    """심장 병력·종격동 방사선 칸 (2026-10-22 추가, draft7 체크리스트 §1.2): yes/no를 조건의 true/false로 읽는다."""
    base = patient()["fields"]["patient"]
    yes = patient(patient={**base, "cardiac_history": present("yes"), "mediastinal_radiation": present("yes")})
    no = patient(patient={**base, "cardiac_history": present("no"), "mediastinal_radiation": present("no")})
    blank = patient(patient={**base, "cardiac_history": {"status": "not_recorded"},
                             "mediastinal_radiation": {"status": "not_recorded"}})
    for field in ("cardiac_history", "mediastinal_radiation"):
        c = cond([item(field, "eq", True)])
        assert ev(c, ps=yes) == "met"
        assert ev(c, ps=no) == "not_met"
        assert ev(c, ps=blank) == "unknown"                       # 기록 없음은 알 수 없음
        assert ev(cond([item(field, "eq", False)]), ps=no) == "met"
    # 지어낸 조건: 누적 용량 기준 또는 심장 위험·종격동 방사선 중 하나 (any_of)
    either = cond(any_of=[{"text": "누적 용량 또는 심장 위험", "items": [
        item("cumulative_dose_mg_m2", "gte", 240), item("cardiac_history", "eq", True),
        item("mediastinal_radiation", "eq", True)]}])
    assert ev(either, ps=yes) == "met"
    assert ev(either, ps=no) == "unknown"                         # 누적 용량을 몰라 알 수 없음


def test_bone_metastasis_by_imaging():
    """"영상으로 골전이 입증" (draft7 체크리스트 §1.2): imaging_findings에 뼈가 confirmed로 있어야 충족."""
    c = cond([item("bone_metastasis", "eq", True)])

    def with_imaging(*finds, sites=None):
        ps = patient(imaging_findings=[{"modality": m, "sites": s, "certainty": cert} for m, s, cert in finds])
        if sites is not None:
            ps["fields"]["recurrence"]["metastatic_sites"] = present(sites)
        return ps

    assert ev(c, ps=with_imaging(("bone_scan", ["bone"], "confirmed"))) == "met"              # VC-0108
    assert ev(c, ps=with_imaging(("PET", ["bone"], "suspected"))) == "unknown"               # VC-0143 의심만
    assert ev(c, ps=with_imaging(("CT", ["liver"], "confirmed"), sites=["liver"])) == "not_met"
    assert ev(c, ps=with_imaging(("CT", ["liver"], "confirmed"), sites=["liver", "bone"])) == "unknown"


def test_stage_by_treatment_timing():
    """치료 시기별 병기 (D 2026-10-29, draft7 체크리스트 §4): 임상은 ct_·cn_·clinical_size_mm, 병리는 pt_·pn_·pathologic_size_mm."""
    neo = patient(stage={"ctnm": present({"t": "T2", "n": "N1", "m": "M0"}), "clinical_size_mm": present(25),
                         "ptnm": {"status": "not_recorded"}})
    assert ev(cond([item("ct_stage", "gte", "T2")]), ps=neo) == "met"
    assert ev(cond([item("cn_status", "eq", "positive")]), ps=neo) == "met"
    assert ev(cond([item("clinical_size_mm", "gt", 20)]), ps=neo) == "met"
    assert ev(cond([item("pt_stage", "gte", "T2")]), ps=neo) == "unknown"           # pT가 없으면 cT로 대신하지 않는다
    assert ev(cond([item("pn_status", "eq", "positive")]), ps=neo) == "unknown"
    assert ev(cond([item("pathologic_size_mm", "gte", 10)]), ps=neo) == "unknown"
    five = patient(stage={"ptnm": present({"t": "T2", "n": "N1mi", "m": "M0"}), "pathologic_size_mm": present(50)})
    assert ev(cond([item("pathologic_size_mm", "gte", 50)]), ps=five) == "met"      # 정확히 5.0cm는 T2지만 5cm 이상
    assert ev(cond([item("pn_status", "eq", "positive")]), ps=five) == "met"        # N1mi는 양성
    for n in ("pN0(i+)", "N0(mol+)", "cN0(i-)"):
        ps = patient(stage={"ptnm": present({"t": "T1", "n": n, "m": "M0"})})
        assert ev(cond([item("pn_status", "eq", "negative")]), ps=ps) == "met"


def test_cumulative_dose_mg_to_mg_m2():
    """누적 용량 (D FIELDS 2026-10-29): doses[]의 total을 더하고, mg이면 Mosteller 체표면적으로 나눈다."""
    def with_doses(total, unit="mg", height=158, weight=58):
        ps = patient(treatment_history=[{"drugs": ["doxorubicin", "cyclophosphamide"], "setting": "adjuvant",
                                         "start_day": 100, "end_day": 160,
                                         "doses": [{"drug": "doxorubicin", "per_admin": {"value": 96, "unit": unit},
                                                    "total": total if total == "No value" else {"value": total, "unit": unit},
                                                    "basis": "estimated"}]}])
        if height is not None:
            ps["fields"]["patient"]["height_cm"] = present(height)
            ps["fields"]["patient"]["weight_kg"] = present(weight)
        return ps
    c240 = cond([item("cumulative_dose_mg_m2", "gte", 240, of={"drugs": ["doxorubicin"]})])
    c180 = cond([item("cumulative_dose_mg_m2", "gte", 180, of={"drugs": ["doxorubicin"]})])
    assert ev(c240, ps=with_doses(288)) == "not_met"                                 # VC-0127: 288mg ÷ 1.596m² = 180.5
    assert ev(c180, ps=with_doses(288)) == "met"
    assert ev(c240, ps=with_doses(288, height=None)) == "unknown"                   # 키·몸무게 없음
    assert ev(c240, ps=with_doses("No value")) == "unknown"
    assert ev(c240, ps=with_doses(300, unit="mg/m2")) == "met"                       # 이미 mg/m²


def test_d_requests_2026_11_02():
    """D 요청 (2026-11-02): 선행 뒤 보조 행은 yptnm, human_review·unmapped가 남으면 알 수 없음, 투약 중 요법의 투여기간."""
    neo_rows = [{"drugs": ["docetaxel"], "setting": "neoadjuvant", "start_day": 10, "end_day": 120}]
    yp = patient(stage={"ctnm": present({"t": "T2", "n": "N1", "m": "M0"}),
                        "yptnm": present({"t": "T1b", "n": "N1a", "m": "M0", "residual_size_mm": 8})},
                 treatment_history=neo_rows)
    assert ev(cond([item("pn_status", "eq", "positive")]), ps=yp) == "met"
    assert ev(cond([item("pt_stage", "gte", "T2")]), ps=yp) == "not_met"
    assert ev(cond([item("pathologic_size_mm", "gte", 10)]), ps=yp) == "not_met"   # 잔존 8 mm
    # 선행요법을 받았는데 yptnm이 없으면 ptnm으로 대신하지 않는다
    no_yp = patient(stage={"ptnm": present({"t": "T2", "n": "N1a", "m": "M0"}), "pathologic_size_mm": present(25)},
                    treatment_history=neo_rows)
    assert ev(cond([item("pn_status", "eq", "positive")]), ps=no_yp) == "unknown"
    assert ev(cond([item("pathologic_size_mm", "gte", 10)]), ps=no_yp) == "unknown"
    # 수술을 먼저 한 환자는 그대로 ptnm
    assert ev(cond([item("pn_status", "eq", "positive")])) == "met"

    left = cond([item("sex", "eq", "FEMALE")])
    assert ev(left) == "met"
    left["unmapped"] = ["지어낸 옮기지 못한 구절"]
    r = evaluate_conditions(left, patient(), record())
    assert r["status"] == "unknown" and r["unknown"] == ["판정하지 못한 조건 1개 (사람 확인 필요)"]
    only = cond()
    only["unmapped"] = ["지어낸 구절"]
    assert ev(only) == "unknown"                                   # 항목 없이 unmapped만 있어도 충족이 아님
    failing = cond([item("sex", "eq", "MALE")])
    failing["human_review"] = ["지어낸 사람 판단 조건"]
    assert ev(failing) == "not_met"                                # 이미 불충족이면 불충족 그대로

    years = cond([item("treatment_years", "lte", 5, of={"drugs": ["anastrozole"]})])
    ongoing = patient(treatment_history=[{"drugs": ["anastrozole"], "setting": "adjuvant", "start_day": 100,
                                          "end_day": None, "ongoing": True, "duration_days": None}])
    assert ev(years, ps=ongoing) == "met"                          # 1400 - 100 = 1300일 (3.6년)
    ongoing["index_day"] = 2100                                    # 2000일 (5.5년)
    assert ev(years, ps=ongoing) == "not_met"
    ongoing["fields"]["treatment_history"][0]["ongoing"] = None    # 투약 중인지 모르면 알 수 없음
    assert ev(years, ps=ongoing) == "unknown"


def test_default_is_final_with_review_note():
    """기본값은 확정 판정 (D 검수 완료 2026-11-04), 이유에 의료진 검토 전 표시."""
    rchunk = {"chunk_id": "r1", "doc_type": "reimbursement", "source": "HIRA-booklet", "drugs": ["capivasertib"],
              "reimbursement": {"source_type": "baseline", "notice_no": "x", "effective_from": "2026-10-01",
                                "conditions": cond([item("pik3ca", "eq", "positive")])}}
    chk = state_conditions_checker(patient(), record(PIK3CA="positive"))
    res = chk({"drugs": ["capivasertib"]}, [rchunk])
    assert res["status"] == "met" and res["reason"].endswith("의료진 검토 전")
    res = state_conditions_checker(patient(), record(PIK3CA="negative"))({"drugs": ["capivasertib"]}, [rchunk])
    assert res["status"] == "not_met" and "의료진 검토 전" in res["reason"]


def test_cycles_total_zero_when_drug_never_given():
    """그 약을 받은 적이 없으면 0주기라 '14주기 이하'를 충족한다. 받았는데 주기 기록이 없거나 이력 칸이 없으면 알 수 없음
    (2026-12-01, VC-0105 T-DM1)."""
    it = item("cycles_total", "lte", 14, of={"drugs": ["trastuzumab emtansine"]})
    assert evaluate_item(it, patient(), record()) is True
    given = {"drugs": ["trastuzumab emtansine"], "setting": "adjuvant", "start_day": 100, "end_day": 300}
    assert evaluate_item(it, patient(treatment_history=[given]), record()) is None
    assert evaluate_item(it, patient(treatment_history=[{**given, "cycles": {"value": 15}}]), record()) is False
    no_history = patient()
    del no_history["fields"]["treatment_history"]
    assert evaluate_item(it, no_history, record()) is None


def test_treatment_years_zero_when_drug_never_given_and_row_drugs_fill_of():
    """'투여기간: 5년' 상한: 그 약을 받은 적이 없으면 0년이라 충족 (cycles_total과 같은 규칙, 2026-12-02).
    of가 없는 항목은 그 급여 행의 약으로 본다 (예전에는 모든 투약 기간을 더했다)."""
    from src.recommend.conditions_eval import _fill_row_drugs
    years = item("treatment_years", "lte", 5)
    assert evaluate_item({**years, "of": {"drugs": ["anastrozole"]}}, patient(), record()) is True   # letrozole만 받음
    filled = _fill_row_drugs(cond([years], any_of=[{"text": "g", "items": [years]}]), ["anastrozole", "abemaciclib"])
    assert filled["all_of"][0]["of"] == {"drugs": ["anastrozole", "abemaciclib"]}
    assert filled["any_of"][0]["items"][0]["of"] == {"drugs": ["anastrozole", "abemaciclib"]}
    long_letrozole = patient(treatment_history=[{"drugs": ["letrozole"], "setting": "adjuvant", "start_day": 0,
                                                 "end_day": 2200, "duration_days": 2200}])
    assert ev(cond([years]), ps=long_letrozole) == "not_met"                        # of 없이 그대로면 모든 투약 6년
    assert ev(_fill_row_drugs(cond([years]), ["anastrozole"]), ps=long_letrozole) == "met"


def test_doctor_confirmed_values_used_for_conditions():
    """화면 1 의사 확정값(confirmed_state)을 판정에 먼저 쓴다 (2026-12-02): 폐경, 골전이 영상, 최근 4주 투약, 이전 요법 없음.
    확정값이 비면 예전처럼 patient_state를 읽는다."""
    from src.recommend.conditions_eval import with_confirmed

    def cs(disease="metastatic", **items):
        return {"items": {"setting.disease": {"confirmed": disease}, **{k: {"confirmed": v} for k, v in items.items()}}}
    rchunk = {"chunk_id": "r1", "drugs": ["anastrozole", "ribociclib"],
              "reimbursement": {"conditions": cond([item("menopause", "eq", "premenopausal"),
                                                    item("bone_metastasis", "eq", True),
                                                    item("prior_drugs", "not_contains", ["AI_nonsteroidal"])])}}
    empty = patient(treatment_history=[])
    check = lambda c: state_conditions_checker(empty, record(), confirmed_state=c)({"drugs": ["x"]}, [rchunk])["status"]  # noqa: E731
    assert check(None) == "not_met"                                                  # patient_state는 폐경 후
    assert check(cs(menopausal_status="premenopausal", bone_metastasis_imaging="yes", prior_regimens=[])) == "met"
    assert check(cs(menopausal_status="premenopausal", bone_metastasis_imaging="yes")) == "unknown"   # 전이성인데 이전 요법 칸 없음
    assert check(cs(menopausal_status="premenopausal", bone_metastasis_imaging=None, prior_regimens=[])) == "unknown"
    assert check(cs(menopausal_status="premenopausal", bone_metastasis_imaging="no", prior_regimens=[])) == "not_met"
    # 조기 결정은 이전 요법이 없으면 화면 1이 그 칸을 '이전 요법 없음'으로 잠그고 저장하지 않는다
    assert with_confirmed(empty, cs("early"))["_confirmed"] == {"no_prior_regimens": True}
    assert "no_prior_regimens" not in with_confirmed(empty, cs("early", prior_regimens=[{"drugs": ["tamoxifen"]}]))["_confirmed"]
    assert with_confirmed(empty, None) is empty


def test_unmapped_phrase_with_known_check_shows_check():
    """D가 unmapped로 둔 '재발 위험이 높은'(40장 ribociclib 보조요법)은 판정하지 않고, 사전(unmapped_checks.csv)의
    NATALEE 확인 기준을 이유에 적는다 (#184 팀 결정 3번, D #188). 사전에 없는 문구는 예전처럼 개수만 적는다."""
    known = evaluate_conditions({"all_of": [], "unmapped": ["재발 위험이 높은"]}, patient(), record())
    assert known["status"] == "unknown" and any("NATALEE" in u and "Ki-67 ≥ 20%" in u for u in known["unknown"])
    other = evaluate_conditions({"all_of": [], "unmapped": ["다른 구절"]}, patient(), record())
    assert other["status"] == "unknown" and other["unknown"] == ["판정하지 못한 조건 1개 (사람 확인 필요)"]


def test_r25_second_line_only_after_team_decision():
    """40장 combo-r25(pembrolizumab + gemcitabine + carboplatin, 기존 요법 2차 이상): #188(D)이 (※) 간주 갈래
    (anthracycline·taxane 선행·보조 → 1차로 간주)를 counts_as_prior_line에서 뺐다. 그래서 선행·보조 A+T 뒤 첫 고식 항암
    환자는 r25가 아니고(9장 고식 1차 r07로 판정), 고식 항암 뒤 실제 2차 이상 환자에게만 r25가 맞는다 (#184 팀 결정 2번)."""
    from src.recommend.conditions_eval import _line_rule
    deem = [{"text": "※ Anthracycline계 및 Taxane을 포함한 선행화학요법 또는 수술후보조요법이 사용된 경우에는 "
                     "1차 투여가 실시된 것으로 간주", "setting": ["neoadjuvant", "adjuvant"], "drugs": ["anthracycline", "taxane"]}]
    rule = {"stage": "palliative_chemo", "line": "2차 이상"}
    adjuvant_at = {"drugs": ["doxorubicin", "cyclophosphamide", "paclitaxel"], "setting": "adjuvant", "start_day": 30,
                   "end_day": 200, "chemo_line": None, "endocrine_line": None}
    first = patient(treatment_history=[adjuvant_at])
    first["fields"]["deemed_lines"] = [{"rule_id": "DEEM-ANTHRA-TAXANE", "status": "met"}]
    second = patient(treatment_history=[adjuvant_at, {"drugs": ["paclitaxel"], "setting": "palliative", "start_day": 900,
                                                      "end_day": 1100, "chemo_line": 1, "endocrine_line": None}])
    assert _line_rule({"line_rule": rule, "counts_as_prior_line": deem}, first) is True    # #188 전: (※)로 2차 간주
    assert _line_rule({"line_rule": rule, "counts_as_prior_line": []}, first) is False     # #188 뒤: 첫 고식 항암은 아님
    assert _line_rule({"line_rule": rule, "counts_as_prior_line": []}, second) is True     # 실제 2차 이상은 그대로


def test_relapse_six_months_after_adjuvant_is_judged():
    """고식 1차 pembrolizumab 행의 human_review '보조요법 종료 후 6개월 이후 재발한 경우 포함'은 팀 결정(2026-12-08, D #211)으로
    판정한다: 보조요법을 받았으면 종료 후 183일이 지나 재발해야 충족, 그 안 재발은 불충족. 보조요법이 없거나 재발이 아니면 충족."""
    phrase = "※ 수술후보조요법 치료 종료 후 6개월 이후 재발한 경우 포함"
    c = {"all_of": [], "human_review": [phrase]}
    hist = patient()["fields"]["treatment_history"]   # 보조 letrozole 종료 700일, 재발 900일 (200일 뒤)
    assert ev(c) == "met"
    early = evaluate_conditions(c, patient(recurrence={"status": present("distant"), "recurrence_day": present(800)}), record())
    assert early["status"] == "not_met" and any("6개월" in f for f in early["failed"])
    assert ev(c, ps=patient(treatment_history=hist[1:])) == "met"                               # 보조요법 없음
    assert ev(c, ps=patient(recurrence={"status": present("none")})) == "met"                    # 진단 시 IV기
    assert ev(c, ps=patient(recurrence={"status": present("distant")})) == "unknown"             # 재발일 모름
    assert ev({"all_of": [], "human_review": [phrase, "다른 구절"]}) == "unknown"                 # 다른 구절은 그대로

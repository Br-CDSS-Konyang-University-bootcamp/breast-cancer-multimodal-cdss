"""[4] LLM 추천 진입점: 프롬프트 → LLM → 후처리 → 형식 검사 (PROJECT.md §7, §15.5).

검색과 LLM은 넘겨받기만 한다 (CLAUDE.md: 모듈끼리는 schemas/ 형식으로만 주고받는다).
- guideline_chunks, reimbursement_chunks: schemas/chunk.json 형식 목록 (C의 검색 결과, D의 급여 청크)
- llm: 함수 (프롬프트 글) -> 답 사전 또는 답 글(JSON). 로컬 모델만 쓴다. llm_link.make_llm()이 llm/ 공용 인터페이스로 만든다.
  함수에 prompt_budget(토큰) 속성이 있으면 질문지를 그 안에 맞춘다 (make_llm은 num_ctx - max_tokens로 붙인다)
- index_status: 화면 하단 요약 (D 제공, schemas/recommendation.json)
"""
import json
import re
from datetime import date, datetime

from llm import LLMOutputError
from src.recommend.clinical_notes import _confirmed, clinical_notes
from src.recommend.confirmed_input import inputs
from src.recommend.postprocess import postprocess
from src.recommend.prompt import fit_prompt, her2_early_relapse_days
from src.recommend.stage_leaf import drop_off_stage_leaves
from src.recommend.validate import validate

SCHEMA_VERSION = "0.1-draft"


def _parse(text):
    """LLM 답에서 JSON만 꺼낸다. 앞뒤 설명이나 ``` 묶음이 있어도 첫 { 부터 마지막 } 까지 읽는다."""
    start, end = (text or "").find("{"), (text or "").rfind("}")
    if start < 0 or end < start:
        raise ValueError("JSON 없음")
    return json.loads(text[start:end + 1])


def _merge_tests(llm_tests, bm_tests):
    """바이오마커 모듈의 검사 공백을 먼저 두고, LLM이 낸 검사를 이어 붙인다 (같은 검사는 한 번)."""
    out, seen = [], set()
    for t in list(bm_tests or []) + list(llm_tests or []):
        if t.get("test") in seen:
            continue
        seen.add(t.get("test"))
        out.append({k: t[k] for k in ("test", "reason", "blocks_therapy") if k in t})
    return out


RETRY_NOTE = """[다시 쓰기] 앞의 답에서 남은 후보가 없다. 근거 문장(rationale)의 각 문장 끝에 [지침 청크 ID]가 없었거나,
받지 않은 ID를 인용했거나, 인용한 지침 청크에 그 약이 없었다. 같은 형식으로 다시 답한다.
rationale의 모든 문장 끝에 아래 지침 청크 ID 중 그 문장의 근거인 것을 [ ] 안에 그대로 붙이고, citations에도 같은 ID를 적는다.
급여 청크 ID만으로는 근거가 되지 않는다. 쓸 수 있는 지침 청크 ID: {ids}"""

# HER2 양성 조기 재발이면 다시 물을 때 2차 치료 청크를 콕 집어 준다 (2026-12-07 VC-0112, postprocess HER2 조기 재발 규칙)
EARLY_NOTE = """보조·선행 항HER2 치료 중이거나 끝낸 뒤 6개월 안에 재발한 HER2 양성 환자라 1차 유도 요법 후보는 지웠다.
[지침 청크]의 2차 치료(Second-line) 권고로 다시 쓴다. 2차 치료 지침 청크 ID: {ids}"""


SCOPE_NOTE = """[다시 쓰기] 앞의 답은 사유 없이 out_of_scope를 true로 했다. 범위 밖은 이 시스템이 다루지 않는 환자(예: 남성,
상피내암)일 때만이고, 그때는 out_of_scope_reason에 이유를 적는다. 범위 밖이 아니면 out_of_scope를 false로 두고
[지침 청크]의 권고로 후보를 쓴다. 이 환자에게 맞는 약 권고가 하나뿐이어도 그 권고로 후보를 쓰고 options를 비워 두지 않는다.
검사가 더 필요하다는 것(tests_needed)은 범위 밖 이유가 아니다. 쓸 수 있는 지침 청크 ID: {ids}"""


def _answer_counts(options, guide_ids):
    """LLM이 낸 주 후보를 내용 없이 숫자로만 적는다 (A 공유 2026-11-05 B-2). 실제 환자로 보고 답 원문은 남기지 않는다
    (사용자 결정 2026-11-05). 무엇 때문에 지워졌는지는 이 숫자와 후처리 로그로 본다."""
    cite_re = re.compile(r"\[([A-Za-z0-9_.:\-]+)\]")
    no_field = sum(1 for o in options if not o.get("citations"))
    no_inline = sum(1 for o in options if not cite_re.search(o.get("rationale") or ""))
    no_guide = sum(1 for o in options
                   if not ({*(o.get("citations") or []), *cite_re.findall(o.get("rationale") or "")} & guide_ids))
    return (f"LLM 답: 주 후보 {len(options)}개, citations 칸이 빈 후보 {no_field}개, "
            f"근거 문장에 [ID]가 없는 후보 {no_inline}개, 받은 지침 청크 ID를 하나도 인용하지 않은 후보 {no_guide}개")


def _menopause_and_ofs(patient_state, confirmed_state):
    """수술 후 bisphosphonate 보조 칸 규칙용 (폐경 상태, 난소 기능 억제를 받는 중인지). 의사 확정값을 먼저 본다.
    OFS는 판정 기준일에 끝나지 않은 LHRH 작용제 투약이 있으면 예."""
    meno = _confirmed(confirmed_state, "menopausal_status")
    fields = (patient_state or {}).get("fields") or {}
    if meno is None:
        f = (fields.get("patient") or {}).get("menopausal_status") or {}
        meno = f.get("value") if f.get("status") == "present" else None
    index_day = (patient_state or {}).get("index_day")
    ofs = any({d.lower() for d in t.get("drugs") or []} & {"goserelin", "leuprolide", "triptorelin"}
              and (t.get("ongoing") or t.get("end_day") is None or (index_day is not None and t["end_day"] >= index_day))
              for t in fields.get("treatment_history") or [])
    return meno, ofs


def _neoadjuvant_drugs(patient_state):
    """선행요법(treatment_history의 setting neoadjuvant)으로 받은 약 이름들. 수술 후 항HER2 후보의 급여 행 고르기에 쓴다."""
    fields = (patient_state or {}).get("fields") or {}
    return sorted({d.lower() for t in fields.get("treatment_history") or [] if t.get("setting") == "neoadjuvant"
                   for d in t.get("drugs") or []})


def _phase_and_bone(patient_state, biomarker_record, confirmed_state):
    """8번 보조 약물 규칙에 쓸 (치료 단계, 뼈 전이 여부). 의사 확정값을 먼저 보고, 없으면 B 판정·patient_state."""
    setting = biomarker_record.get("setting") or {}
    phase = _confirmed(confirmed_state, "setting.phase")
    if phase not in ("neoadjuvant", "adjuvant"):
        phase = setting.get("line") if setting.get("line") in ("neoadjuvant", "adjuvant") else None
    sites = _confirmed(confirmed_state, "metastatic_sites")
    if sites is None:
        field = (((patient_state or {}).get("fields") or {}).get("recurrence") or {}).get("metastatic_sites") or {}
        sites = field.get("value") if field.get("status") == "present" else None
    bone = setting.get("disease") == "metastatic" and isinstance(sites, list) and "bone" in sites
    return phase, bone


def recommend(confirmed_state, tests_needed, guideline_chunks, reimbursement_chunks, llm, index_status,
              model_name, today=None, conditions_checker=None):
    """화면 1 확정값(confirmed_state) 한 명 -> (recommendation, 후처리 로그, 형식 오류 목록). patient_state는 받지 않는다.
    질문지·마커 관문·후처리·안전 확인·참고란은 확정값만으로 만든 입력을 읽는다 (confirmed_input.inputs, 2026-12-03·07).
    tests_needed는 검사 권고 목록이다 (화면 2는 B tests_needed_confirmed로 확정값 기준 계산, 2026-12-09)."""
    state, record = inputs(confirmed_state, tests_needed)
    return recommend_state(state, record, guideline_chunks, reimbursement_chunks, llm, index_status, model_name, today,
                           conditions_checker, confirmed_state)


def recommend_state(patient_state, biomarker_record, guideline_chunks, reimbursement_chunks, llm, index_status,
                    model_name, today=None, conditions_checker=None, confirmed_state=None):
    """patient_state 모양의 상태로 추천 (recommend()가 확정값으로 만든 상태를 넘긴다. 규칙 시험은 상태를 직접 만든다).
    질문지 길이 때문에 뺀 지침 청크는 후처리에서도 받지 않은 청크로 본다. 급여 청크는 후처리에 모두 넘긴다.
    confirmed_state를 주면 참고란·질문지가 의사 확정값(장기 위기, 금기 계열, 차수, 단계)을 먼저 본다."""
    today = today or date.today()
    base = {"schema_version": SCHEMA_VERSION, "patient_ref": biomarker_record.get("patient_ref"),
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "model": model_name,
            "index_status": index_status}
    # 질문지 길이 때문에 뺀 지침 청크는 후처리에서도 받지 않은 청크로 본다 (모델이 보지 못한 근거는 인용할 수 없음).
    # 급여 청크는 빼더라도 후처리에는 모두 넘긴다. 5번 규칙이 약이 맞는 급여 행을 규칙으로 붙이는데, 질문지에서 빠진
    # 행까지 버리면 맞는 행이 있어도 '급여 기준 없음'이 된다 (D 확인 2026-11-04, VC-0101 fulvestrant 단독의 r06)
    all_reimbursement = list(reimbursement_chunks or [])
    phase, bone = _phase_and_bone(patient_state, biomarker_record, confirmed_state)
    # 수술 먼저 한 보조요법 결정에서 병리 조건(pT/pN)이 환자와 다른 그림 경로 잎은 질문지에 넣지 않는다 (stage_leaf.py)
    guideline_chunks, stage_log = drop_off_stage_leaves(guideline_chunks, patient_state, phase,
                                                        _neoadjuvant_drugs(patient_state))
    prompt, guideline_chunks, _, log = fit_prompt(
        patient_state, biomarker_record, guideline_chunks, reimbursement_chunks, getattr(llm, "prompt_budget", None),
        confirmed_state)
    log = stage_log + log
    reimbursement_chunks = all_reimbursement
    guide_ids = [c["chunk_id"] for c in guideline_chunks]
    menopausal, ofs = _menopause_and_ofs(patient_state, confirmed_state)
    early = her2_early_relapse_days(patient_state, biomarker_record, confirmed_state)

    def ask(text):
        """LLM에 한 번 묻고 후처리까지. (후처리 결과, LLM이 낸 주 후보 수)."""
        try:
            if not guideline_chunks:   # 근거 청크가 없으면 LLM을 부르지 않는다. 후처리가 '지침 검색 결과 없음'으로 (A 결정 2026-12-07)
                log.append("지침 검색 결과 없음이라 LLM을 부르지 않음")
                return postprocess({"options": []}, biomarker_record, guideline_chunks, reimbursement_chunks, today)[0], 0
            answer = llm(text)
            raw = answer if isinstance(answer, dict) else _parse(answer)   # llm_link는 사전, 글로 답하는 함수는 글
        except (ValueError, LLMOutputError) as e:
            raw = {"options": [], "out_of_scope": True, "out_of_scope_reason": f"LLM 답을 읽을 수 없음 ({e})"}
            log.append(raw["out_of_scope_reason"])
        rec = {"options": raw.get("options") or [], "supportive_options": raw.get("supportive_options") or [],
               "tests_needed": raw.get("tests_needed") or [],
               "out_of_scope": bool(raw.get("out_of_scope")), "out_of_scope_reason": raw.get("out_of_scope_reason"),
               "conflicts": raw.get("conflicts") or []}
        if rec["out_of_scope"] and not (rec["out_of_scope_reason"] or "").strip() and guideline_chunks:
            # 사유 없는 범위 밖 판정은 믿지 않는다. 범위 밖 환자(남성, 상피내암 등)는 이유를 적어야 한다
            # (D 확인 2026-11-12, VC-0126: HR+ 전이 환자인데 사유 없이 out_of_scope true)
            log.append("LLM이 사유 없이 범위 밖으로 답함")
            rec["out_of_scope_reason"] = "LLM이 사유 없이 범위 밖으로 답함 (확인 필요)"
            noreason[0] = True
        if not rec["options"] and not rec["out_of_scope"]:
            log.append("LLM이 후보를 내지 않음 (out_of_scope도 false)")   # A 전달 §5.3 VC-0126
        log.append(_answer_counts(rec["options"], set(guide_ids)))
        out, post_log = postprocess(rec, biomarker_record, guideline_chunks, reimbursement_chunks, today,
                                    conditions_checker, phase=phase, bone_metastasis=bone,
                                    high_risk_early=_confirmed(confirmed_state, "high_risk_early"),
                                    menopausal=menopausal, ofs=ofs, pcr=_confirmed(confirmed_state, "pcr"),
                                    neo_drugs=_neoadjuvant_drugs(patient_state),
                                    endocrine_relapse_12m=_confirmed(confirmed_state, "endocrine_relapse_12m"),
                                    her2_early_relapse_days=early)
        log.extend(post_log)
        return out, len(rec["options"])

    noreason = [False]
    rec, asked = ask(prompt)
    # LLM이 낸 주 후보가 후처리에서 모두 지워지면 한 번만 다시 묻는다. 무엇이 빠졌는지와 쓸 수 있는 지침 청크 ID를
    # 콕 집어 알려 준다 (A 공유 2026-11-05 B-1: 근거 문장에 [청크ID]가 없어 6건이 빈 결과). 다시 온 답도 같은 후처리를 거친다
    if asked and not rec["options"]:
        log.append("주 후보가 모두 지워져 LLM에 한 번 다시 물음")
        second = [c["chunk_id"] for c in guideline_chunks if "2L" in (c.get("line") or [])] if early is not None else []
        rec, _ = ask(prompt + "\n\n" + RETRY_NOTE.format(ids=", ".join(guide_ids))
                     + ("\n" + EARLY_NOTE.format(ids=", ".join(second)) if second else ""))
    elif noreason[0] and not rec["options"]:
        log.append("사유 없는 범위 밖 판정이라 LLM에 한 번 다시 물음")
        noreason[0] = False
        rec, _ = ask(prompt + "\n\n" + SCOPE_NOTE.format(ids=", ".join(guide_ids)))
    rec["tests_needed"] = _merge_tests(rec["tests_needed"], biomarker_record.get("tests_needed"))
    rec["clinical_notes"] = clinical_notes(patient_state, rec["options"], guideline_chunks, confirmed_state)
    result = {**base, **rec}
    return result, log, validate(result)

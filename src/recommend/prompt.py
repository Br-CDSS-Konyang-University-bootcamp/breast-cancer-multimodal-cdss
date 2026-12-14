"""[4] LLM 프롬프트 만들기 (PROJECT.md §7 프롬프트 입력).

넣는 것: 구조화된 환자 상태(차트 원문·인용은 넣지 않음), 바이오마커 상태값과 판정 이유, 검사 공백,
지침 청크(출처·버전·쪽·근거 수준), 지침 소단원(같은 소단원은 한 번만), 급여 청크(공고 번호·시행일).
급여 청크의 소단원 본문은 넣지 않는다 (ID만). 급여 조건은 LLM이 아니라 conditions_eval.py가 판정하고,
같은 소단원이 행마다 반복되어 질문지가 문맥을 넘었기 때문이다 (A 전달 handoff_recommend_prompt_to_B_2026-11-02.md,
VC-0103 질문지 81,998자 중 급여 소단원 56,917자).
질문지가 모델 문맥(num_ctx - max_tokens)을 넘으면 Ollama가 앞부분(지시문·환자)을 버리므로, fit_prompt()가
뒤쪽 청크부터 빼서 맞춘다. 로컬 모델에만 넘긴다 (CLAUDE.md: 환자 차트는 외부 API로 보내지 않는다).
"""
import json
import re

from src.recommend.conditions_eval import _drug_classes

INSTRUCTIONS = """너는 유방암 처방 후보를 정리하는 도우미다. 아래 규칙을 지킨다.
1. 아래 [지침 청크]와 [급여 청크]에 있는 내용만 쓴다. 청크에 없는 약, 수치, 근거는 쓰지 않는다.
2. rationale의 모든 문장 끝에 근거 청크 ID를 [청크ID] 형식으로 붙인다. 예: "PIK3CA 변이 환자에게 권고된다 [esmo-mbc-2026-05-luminal-2l-49918b]."
   [ID]가 없는 문장은 지워지고, 남은 문장이 없는 후보는 통째로 지워진다. citations 칸에만 적는 것으로는 부족하다.
   근거는 [지침 청크]의 ID로 단다. [급여 청크]의 ID만으로는 근거가 되지 않는다.
   청크 ID는 [지침 청크]·[급여 청크]의 대괄호 안 ID를 그대로 쓴다. [지침 소단원]의 ID는 인용하지 않는다.
   [지침 청크]는 이 환자와 관련이 높은 순서로 놓여 있으니 앞의 청크부터 확인한다.
   rationale은 한국어 문장으로 쓴다. 약 이름, 요법, 병기, 바이오마커 같은 의학 용어는 영어 그대로 두고 문장을 잇는 말만 한국어로 쓴다.
   예: "node-positive disease 환자에게 pertuzumab을 trastuzumab에 추가하는 것이 adjuvant setting에서 권고된다 [esmo-ebc-2024-02-her2pos-c58918]."
3. 바이오마커 판정은 [바이오마커]의 상태값을 그대로 따른다. 바꾸거나 새로 판정하지 않는다.
4. 바이오마커가 not_done·not_recorded·unknown·retest_needed이면 그 바이오마커가 필요한 치료는 추천하지 말고 tests_needed에 적는다.
5. reimbursement: 급여 청크의 조건이 모두 확인되면 covered, 급여 청크는 있지만 조건을 다 확인할 수 없으면 covered_conditions_unverified,
   허가초과 인정 청크와 맞으면 offlabel_approved, 둘 다 없으면 no_criteria. no_criteria를 "비급여"로 단정하지 않는다.
6. [지침 청크]에 이 환자에게 맞는 요법이 여러 개 있으면 요법마다 후보를 하나씩 쓴다 (최대 5개). 같은 요법을 두 번 쓰지 않는다.
   drugs에는 그 요법의 약 일반명을 모두 쓰고, evidence에는 인용한 지침 청크의 LoE·GoR를 그대로 쓴다.
7. [환자]의 disease·line_endocrine·line_chemo·phase에 맞는 치료만 쓴다. 예: metastatic 환자에게 수술전·수술후보조요법을 쓰지 않고,
   phase가 neoadjuvant(수술 전 결정)이면 수술 후 보조요법 권고를 쓰지 않는다.
   deemed_lines_met·high_risk_early·positive_markers는 [지침 청크]의 권고 조건과 맞춰 보는 데 쓴다.
   her2_early_relapse_days가 있으면 보조·선행 항HER2 치료 중이거나 끝낸 뒤 6개월 안에 재발한 HER2 양성 환자다(값은 끝난 뒤 며칠).
   [지침 청크]의 2차 치료(Second-line) 권고로 후보를 쓰고, 1차 유도 요법(taxane·trastuzumab·pertuzumab, 유지요법)은 쓰지 않는다.
8. 골 보호제(denosumab, zoledronic acid, pamidronate, ibandronate, clodronate, bisphosphonate)는 options에 넣지 않고
   supportive_options(함께 처방할 보조 약물)에만 쓴다. 뼈 전이 환자의 골 보호제 권고나 수술 후 보조요법 단계의 bisphosphonate 권고가
   [지침 청크]에 있으면 주 처방과 상관없이 supportive_options에 쓴다. 수술 전(선행요법) 결정에는 쓰지 않는다.
9. 지침 청크로 답할 수 없으면 options를 비우고 out_of_scope를 true로, out_of_scope_reason에 이유를 적는다.
10. 아래 JSON 형식으로만 답한다. 다른 글은 쓰지 않는다."""

OUTPUT_FORMAT = """{"options": [{"therapy": "", "drugs": [""], "rationale": "", "evidence": "LoE I, GoR A",
  "citations": ["지침 청크 ID"], "reimbursement": "covered | covered_conditions_unverified | offlabel_approved | no_criteria",
  "reimbursement_reason": "충족한 조건 또는 빠진 조건", "reimbursement_citations": ["급여 청크 ID"]}],
 "supportive_options": [{"therapy": "골 보호제 이름", "drugs": [""], "rationale": "", "evidence": "", "citations": ["지침 청크 ID"],
  "reimbursement": "", "reimbursement_reason": "", "reimbursement_citations": []}],
 "tests_needed": [{"test": "", "reason": ""}], "out_of_scope": false, "out_of_scope_reason": null, "conflicts": []}"""


def _value(field):
    """patient_state 칸에서 값만. 기록 없음·미시행은 상태 그대로."""
    if not isinstance(field, dict):
        return field
    return field.get("value") if field.get("status") == "present" else field.get("status")


def _confirmed(confirmed_state, key):
    item = ((confirmed_state or {}).get("items") or {}).get(key)
    return item.get("confirmed") if isinstance(item, dict) else None


def _deemed_met(patient_state, confirmed_state):
    """충족한 심평원 차수 간주 규칙 ID. 의사 확정값을 먼저 보고, 없으면 patient_state."""
    conf = _confirmed(confirmed_state, "deemed_lines")
    if isinstance(conf, dict):
        return [k for k, v in conf.items() if v == "met"]
    rows = ((patient_state or {}).get("fields") or {}).get("deemed_lines") or []
    return [d.get("rule_id") for d in rows if d.get("status") == "met"]


HER2_POS = ("HR+/HER2+", "HR-/HER2+")
# 심평원 DEEM-HER2ADC-6M과 같은 6개월(183일). ESMO '6-12 months' 상한 12개월로 하면 6~12개월 재발은 ESMO 2차·심평원 1차로
# 갈려 C 검색(심평원 간주)과도 어긋나 추천이 비었다 (VH-T0561 307일). 두 기준이 같은 6개월로 둔다 (A 결정 2026-12-07)
HER2_EARLY_RELAPSE_DAYS = 183


def her2_early_relapse_days(patient_state, biomarker_record, confirmed_state=None):
    """HER2 양성 전이성 환자의 고식 항암 1차 결정에서, 보조·선행 항HER2 치료(HER2 표적치료 계열 약이 든 요법) 중이거나
    끝낸 뒤 183일 안에 재발했으면 그 간격(일, 투여 중 재발은 0). 아니면 None.
    ESMO MBC 2026은 이 환자에게 2차 선택지를 권한다 (her2-1l b8e579 [II, B], 그림 6 각주 b 'recurrence during or within
    6-12 months of completing adjuvant treatment'). 원문은 pertuzumab-trastuzumab·T-DM1 보조인데 trastuzumab 단독 보조도
    같게 본다 (C 정답지 VC-0112). 심평원 6개월 간주(DEEM-HER2ADC-6M)는 급여 판정이 따로 본다."""
    setting = biomarker_record.get("setting") or {}
    line = _confirmed(confirmed_state, "setting.line_chemo") or setting.get("line_chemo")
    if biomarker_record.get("subtype") not in HER2_POS or setting.get("disease") != "metastatic" or line != "1L":
        return None
    f = (patient_state or {}).get("fields") or {}
    cell = (f.get("recurrence") or {}).get("recurrence_day") or {}
    day = cell.get("value") if cell.get("status") == "present" else None
    if not isinstance(day, (int, float)):
        return None
    gaps = []
    for t in f.get("treatment_history") or []:
        if t.get("setting") not in ("adjuvant", "neoadjuvant") or not any(
                "her2-targeted therapy" in _drug_classes().get((d or "").lower(), ()) for d in t.get("drugs") or []):
            continue
        start, end = t.get("start_day"), t.get("end_day")
        if isinstance(start, (int, float)) and start > day:
            continue
        if t.get("ongoing") or (isinstance(end, (int, float)) and end >= day):
            gaps.append(0)
        elif isinstance(end, (int, float)):
            gaps.append(day - end)
    return min(gaps) if gaps and min(gaps) <= HER2_EARLY_RELAPSE_DAYS else None


def patient_summary(patient_state, biomarker_record, confirmed_state=None):
    """프롬프트에 넣을 환자 요약 (구조화 값만, 원문 인용 없음).
    phase·high_risk_early·deemed_lines_met은 A 공유 2026-11-05 B-8·B-11 (LLM이 수술 전후와 위험도, 조기 재발을 몰랐음).
    차수는 고식적 내분비·항암 차수 둘이다 (의사 확정값을 먼저 보고, 없으면 biomarker_record). 전체 차수는 2026-11-18 삭제."""
    f = (patient_state or {}).get("fields") or {}
    setting = biomarker_record.get("setting") or {}
    phase = _confirmed(confirmed_state, "setting.phase")
    if phase not in ("neoadjuvant", "adjuvant"):
        phase = setting.get("line") if setting.get("line") in ("neoadjuvant", "adjuvant") else None
    early = her2_early_relapse_days(patient_state, biomarker_record, confirmed_state)
    return {
        "phase": phase,
        # 해당 환자에게만 넣는다 (2026-12-07 VC-0112: 규칙 ID DEEM-HER2ADC-6M만으로는 LLM이 2차 선택지를 고르지 않았다)
        **({"her2_early_relapse_days": early} if early is not None else {}),
        "high_risk_early": _confirmed(confirmed_state, "high_risk_early"),
        "deemed_lines_met": _deemed_met(patient_state, confirmed_state),
        "positive_markers": [r["marker"] for r in biomarker_record.get("records") or []
                             if r.get("status") in ("positive", "low", "ultralow")],
        "subtype": biomarker_record.get("subtype"),
        # ESMO EBC 그림 5의 Luminal A-like / B-like 경로를 고르는 데 쓴다 (2026-11-18). 의사 확정값을 먼저 본다
        "molecular_subtype": _confirmed(confirmed_state, "molecular_subtype") or biomarker_record.get("molecular_subtype"),
        "disease": setting.get("disease"),
        "line_endocrine": _confirmed(confirmed_state, "setting.line_endocrine") or setting.get("line_endocrine"),
        "line_chemo": _confirmed(confirmed_state, "setting.line_chemo") or setting.get("line_chemo"),
        "line_reason": setting.get("reason"),
        "prior_drug_classes": setting.get("prior_drug_classes") or [],
        "menopausal_status": _value((f.get("patient") or {}).get("menopausal_status")),
        "histology": _value((f.get("diagnosis") or {}).get("histology")),
        "metastatic_sites": _value((f.get("recurrence") or {}).get("metastatic_sites")),
        "treatment_history": [{"drugs": t.get("drugs"), "setting": t.get("setting"),
                               "endocrine_line": t.get("endocrine_line"), "chemo_line": t.get("chemo_line"),
                               "best_response": t.get("best_response"), "stop_reason": t.get("stop_reason")}
                              for t in f.get("treatment_history") or []],
    }


# 40장 표에서 위 행과 병합된 칸의 글을 D가 아래 행 청크에 옮겨 적은 부분 (D #184: '(허가사항 칸 병합, 연번 26 글)\n…').
# 같은 ribociclib 허가사항이 r26~r29에 네 번 들어가 질문지가 길어졌다 (D #188, VC-0106 질문지 길이 제한)
_MERGED_RE = re.compile(r"\n\((허가사항|급여기준) 칸 병합, 연번 (\d+) 글\)\n.*?(?=\n\((?:허가사항|급여기준) 칸 병합, 연번 \d+ 글\)\n|\Z)",
                        re.DOTALL)
_ROW_NO_RE = re.compile(r"-combo-r(\d+)$")


def _dedupe_merged(chunks):
    """급여 청크 글에서 옮겨 적은 병합 칸 글은, 원래 행이 질문지에 있거나 앞 청크에 이미 한 번 나왔으면 '같음'으로 줄인다.
    질문지에서만 줄이고 청크는 그대로 둔다. {chunk_id: 줄인 글}."""
    rows = {int(m.group(1)) for c in chunks if (m := _ROW_NO_RE.search(c.get("chunk_id") or ""))}
    seen, out = set(), {}
    for c in chunks:
        def short(m):
            key = (m.group(1), int(m.group(2)))
            if key[1] in rows or key in seen:
                return f"\n({key[0]} 칸 병합: 연번 {key[1]} 글과 같음)"
            seen.add(key)
            return m.group(0)
        out[c["chunk_id"]] = _MERGED_RE.sub(short, c.get("text") or "")
    return out


REIMB_BRIEF_CHARS = 300


def _reimb_brief(text, chunk=None):
    """질문지에 넣을 급여 청크 글: 위치(장·투여단계)와 항암요법 줄까지만. 투여대상·조건 글은 뺀다.
    급여 분류·인용은 후처리가 받은 급여 청크 전부로 규칙(약 맞춤, conditions_checker)으로 다시 정해 LLM이 조건 글을 읽을
    필요가 없다. 조건 글이 질문지의 약 70%를 차지해 46건 중 다수가 길이 제한에 걸려 청크가 빠졌다 (2026-12-07, VC-0141
    급여 청크 20,075토큰·청크 40개 뺌).
    '투여대상' 줄이 없는 행(40장 병용요법 combo-r21~r31, Ⅳ 기타 약제 supp-*)은 표 칸이 섞여 앞 줄에 약 이름이 없다.
    머리 줄과 청크의 요법 칸(reimbursement.regimen)을 쓰고, 요법 칸에 약 이름이 없으면(예: 'G-CSF 주사제') 약 목록을
    붙인다 (D #214 2026-12-08: 앞 세 줄만 넣었더니 ribociclib·capivasertib·olaparib 등이 질문지에서 빠졌다).
    그 밖의 행이 아닌 청크(장 머리말·주석)는 앞 세 줄만"""
    lines = (text or "").split("\n")
    k = next((i for i, x in enumerate(lines) if x.startswith("투여대상")), None)
    reimb = (chunk or {}).get("reimbursement") or {}
    regimen = [r for r in reimb.get("regimen") or [] if r]
    if k is not None and k <= 4:
        keep = lines[:k]
    elif regimen:
        drugs = reimb.get("drugs") or (chunk or {}).get("drugs") or []
        joined = " / ".join(regimen)
        keep = [lines[0], f"항암요법: {joined}"]
        if drugs and not any(d.lower() in joined.lower() for d in drugs):
            keep.append(f"약: {', '.join(drugs)}")
    else:
        keep = lines[:3]
    out = "\n".join(keep)
    return out if len(out) <= REIMB_BRIEF_CHARS else out[:REIMB_BRIEF_CHARS] + "…"


def _chunk_block(c, text=None):
    head = (f"[{c['chunk_id']}] {c.get('source')} {c.get('version')} · {c.get('section')} · "
            f"p.{c.get('page_start')}")
    ev = c.get("evidence") or {}
    if ev.get("loe") or ev.get("gor"):
        head += f" · LoE {ev.get('loe')}, GoR {ev.get('gor')}"
    r = c.get("reimbursement") or {}
    if r:
        head += f" · 공고 {r.get('notice_no')} 시행 {r.get('effective_from')} ({r.get('source_type')})"
    if c.get("parent"):
        head += f" · 소단원 [{c['parent']['chunk_id']}]"
    return "\n".join([head, (c.get("text") or "") if text is None else text])


def _parent_blocks(chunks):
    """지침 청크의 소단원 본문. 같은 소단원은 한 번만 (A 전달 §6 1번)."""
    out, seen = [], set()
    for c in chunks:
        p = c.get("parent") or {}
        if p.get("chunk_id") and p["chunk_id"] not in seen:
            seen.add(p["chunk_id"])
            out.append(f"[{p['chunk_id']}]\n{p.get('text') or ''}")
    return out


# 수술 먼저 TNBC에만 넣는다 (2026-12-11: TCGA 수술 먼저 TNBC 13명이 그림 7 잎 '6-8 cycles systemic ChT'를 인용해 capecitabine
# 단독을 1순위로 냈다. ESMO 보조 capecitabine은 선행 항암 뒤 잔존암 권고 tnbc-cd090b). 다른 환자의 질문지는 그대로 둔다
SURGERY_FIRST_TNBC = ("11. 이 환자는 선행요법 없이 수술을 먼저 한 TNBC다. 선행 항암 뒤 잔존암(residual disease) 환자에게 주는 "
                      "capecitabine 단독은 쓰지 않고, [지침 청크]의 수술 후 표준 항암 요법(약 조합)을 쓴다.")


def surgery_first_tnbc(summary):
    """patient_summary 값으로 본 수술 먼저 TNBC (수술 후 결정, 전이 아님, 선행요법 기록 없음)."""
    return summary.get("subtype") == "TNBC" and summary.get("disease") != "metastatic" and summary.get("phase") == "adjuvant" \
        and not any(t.get("setting") == "neoadjuvant" for t in summary.get("treatment_history") or [])


def build_prompt(patient_state, biomarker_record, guideline_chunks, reimbursement_chunks, confirmed_state=None):
    """LLM에 넘길 글 한 덩어리."""
    records = [{"marker": r["marker"], "status": r["status"], "reason": r["reason"]}
               for r in biomarker_record.get("records") or []]
    parents = _parent_blocks(guideline_chunks)
    short = _dedupe_merged(reimbursement_chunks or [])
    summary = patient_summary(patient_state, biomarker_record, confirmed_state)
    parts = [
        INSTRUCTIONS + ("\n" + SURGERY_FIRST_TNBC if surgery_first_tnbc(summary) else ""),
        "[환자]\n" + json.dumps(summary, ensure_ascii=False),
        "[바이오마커]\n" + json.dumps(records, ensure_ascii=False),
        "[검사 공백]\n" + json.dumps(biomarker_record.get("tests_needed") or [], ensure_ascii=False),
        "[지침 청크]\n" + ("\n\n".join(_chunk_block(c) for c in guideline_chunks) or "(없음)"),
    ]
    if parents:
        parts.append("[지침 소단원] (지침 청크의 앞뒤 문맥. 인용은 지침 청크 ID로 한다)\n" + "\n\n".join(parents))
    parts += [
        "[급여 청크] (행마다 위치와 요법만 적었다. 급여 조건은 후처리 규칙이 판정한다)\n" + ("\n\n".join(_chunk_block(c, _reimb_brief(short[c["chunk_id"]], c)) for c in reimbursement_chunks or [])
                         or "(없음)"),
        "[출력 형식]\n" + OUTPUT_FORMAT,
    ]
    return "\n\n".join(parts)


# 토큰 수 어림: 한글·한자는 글자당 2토큰, 그 밖(영문·숫자·기호·공백)은 3.3글자당 1토큰.
# 모델 토크나이저 없이 넉넉하게 잡는다. 2026-12-07 qwen3:14b로 46건 질문지의 실제 토큰(prompt_eval_count)을 재니
# 한글 1.7토큰·그 밖 3.6글자당 1토큰이었고, 옛 어림(한글 1토큰·3글자당 1)은 최대 22% 적게 잡아 27건이 한도를 넘었다
# (VC-0119 실제 14,189 > 12,288, 답 JSON이 중간에 끊김). 이 어림은 46건 모두 실제보다 5% 이상 많다
_WIDE_RE = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3\u4e00-\u9fff]")
SAFETY_TOKENS = 256   # 어림 오차 여유


def estimate_tokens(text):
    wide = len(_WIDE_RE.findall(text or ""))
    return 2 * wide + ((len(text or "") - wide) * 10 + 32) // 33


def fit_prompt(patient_state, biomarker_record, guideline_chunks, reimbursement_chunks, budget=None, confirmed_state=None):
    """질문지가 budget(토큰) 안에 들도록 뒤쪽 청크부터 뺀다 (A 전달 §6 2번, 잘린 채로 조용히 돌지 않게).
    급여 청크를 뒤에서부터 먼저 빼고, 그래도 넘으면 지침 청크를 뒤에서부터 뺀다 (지침 청크는 1개는 남긴다).
    돌려주는 것: (질문지, 넣은 지침 청크, 넣은 급여 청크, 로그). budget이 없으면 자르지 않는다."""
    guide, reimb = list(guideline_chunks or []), list(reimbursement_chunks or [])
    prompt = build_prompt(patient_state, biomarker_record, guide, reimb, confirmed_state)
    log = []
    if not budget:
        return prompt, guide, reimb, log
    limit = budget - SAFETY_TOKENS
    dropped = []
    while estimate_tokens(prompt) > limit and (reimb or len(guide) > 1):
        dropped.append((reimb or guide).pop()["chunk_id"])
        prompt = build_prompt(patient_state, biomarker_record, guide, reimb, confirmed_state)
    if dropped:
        log.append(f"질문지 길이 제한({budget}토큰)으로 청크 {len(dropped)}개 뺌: {', '.join(reversed(dropped))}")
    if estimate_tokens(prompt) > limit:
        log.append(f"경고: 청크를 빼도 질문지가 길이 제한을 넘음 (어림 {estimate_tokens(prompt)}토큰 > {limit})")
    return prompt, guide, reimb, log

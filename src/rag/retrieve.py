# src/rag/retrieve.py
# B의 추천 모듈(src/recommend/pipeline.py의 recommend)에 넘길 지침·급여 청크를 한 번에 준비한다.
#     from src.rag import retrieve_for_recommend, close_searcher
#     guideline_chunks, reimbursement_chunks = retrieve_for_recommend(confirmed_state, as_of="2026-10-21")
#     (옛 방식도 받는다: retrieve_for_recommend(patient_state, biomarker_record, as_of=...))
# 입력:
#   - confirmed_state(schemas/confirmed_state.json, 화면 1에서 의사가 확정한 값): items.*.confirmed만 읽는다
#     (from_confirmed_state). 2단계는 이 파일 하나만 받는다 (src/input/handoff_confirmed_state_to_B.md)
#   - 옛 방식: biomarker_record(B) + patient_state(A). B가 confirmed_state로 바꿀 때까지 둔다. 부르면 경고(OldInputWarning)를 낸다:
#     재발 시점 값(endocrine_relapse_12m)·결정 차수·장기 위기·금기 계열이 빠져 결과가 틀릴 수 있다
#     (A 통합 점검 2026-10-29 §1.1: VC-0103 1위가 AI-CDK4/6 갈래로 바뀜)
# 하는 일:
#   1. 입력에서 질의에 쓸 환자 정보를 꺼낸다 (from_confirmed_state 또는 patient_from_state)
#   2. 지침: 주 검색(search_args) + 부위별·de novo 추가 검색(extra_search_args). 부모 소단원을 붙인다 (B의 프롬프트가 쓴다).
#      알고리즘 그림 경로(chunk_kind = algorithm)는 같은 조건으로 따로 찾아 뒤에 붙인다 (권고와 함께 찾으면 권고가 밀린다)
#   3. 급여: 찾은 지침 권고에 나오는 약마다 search_reimbursement로 급여 행을 찾는다. recommend()는 LLM에 묻기 전에
#      급여 청크를 받아야 하는데, 후보 약은 지침 권고에 이미 있으므로 그 약으로 미리 찾는다. 약 하나씩 찾는 이유:
#      권고 하나에 대안 약이 함께 적혀 있어(예: elacestrant or imlunestrant) 묶어서 찾으면 '모두 포함' 규칙에 걸린다
# A·B의 내부 코드는 가져오지 않고 공용 스키마 형식(patient_state, biomarker_record, chunk)만 읽는다.
import csv
import re
import warnings

from .chunk_common import BASE_DIR
from .query import PRIOR_CHEMO_QUERY, TAG_TO_MARKER, extra_search_args, search_args

DRUG_CLASSES_CSV = BASE_DIR / "data" / "dictionaries" / "drug_classes.csv"
# 이전 치료로 질의에 넣지 않는 계열 (보조약·골 보호제 등은 차수 권고와 관계없다)
SKIP_CLASSES = {"Bone-modifying Agent", "Supportive Care", "Vaccine", "Other", "Unknown"}

_drug_info = None


def _drug_classes() -> dict:
    global _drug_info
    if _drug_info is None:
        with open(DRUG_CLASSES_CSV, encoding="utf-8-sig", newline="") as f:
            _drug_info = {r["generic_name"].strip().lower(): (r["drug_class"], r["drug_subclass"])
                          for r in csv.DictReader(f)}
    return _drug_info


def _value(field):
    """추출값({status, value})에서 값. 값이 없거나 괄호 코드([Not Available] 등)면 None."""
    if not isinstance(field, dict) or field.get("status") != "present":
        return None
    value = field.get("value")
    return None if isinstance(value, str) and value.startswith("[") else value


def patient_from_state(patient_state: dict, disease: str = None) -> dict:
    """patient_state → query.search_args가 받는 환자 정보.
    disease(현재 병기 범주, biomarker_record.setting.disease)가 metastatic일 때만 이전 치료를 넣는다:
    조기·국소 진행성의 선행요법 정보는 pcr로 들어가고, '이전 치료'는 전이성 차수 권고를 가르는 데 쓴다."""
    f = (patient_state or {}).get("fields") or {}
    stage, recurrence = f.get("stage") or {}, f.get("recurrence") or {}
    sites = []
    for value in (_value(stage.get("metastatic_sites")), _value(recurrence.get("metastatic_sites"))):
        for site in value if isinstance(value, list) else []:
            if site not in sites:
                sites.append(site)
    menopausal = _value((f.get("patient") or {}).get("menopausal_status"))
    subclasses, classes = [], []
    if disease == "metastatic":
        info = _drug_classes()
        for therapy in f.get("treatment_history") or []:
            for drug in therapy.get("drugs") or []:
                drug_class, subclass = info.get(str(drug).strip().lower(), ("", ""))
                if drug_class in SKIP_CLASSES or not drug_class:
                    continue
                if subclass and subclass not in subclasses:
                    subclasses.append(subclass)
                elif not subclass and drug_class not in classes:
                    classes.append(drug_class)
    return {
        "metastatic_sites": sites,
        "menopausal_status": menopausal if menopausal != "indeterminate" else None,
        "pcr": _value((f.get("neoadjuvant_response") or {}).get("pcr")),
        "stage_at_diagnosis": _value(stage.get("disease_extent")),
        "prior_subclasses": subclasses,
        "prior_classes": classes,
    }


# ---------- confirmed_state (의사 확정값) ----------

# 내분비 차수로 주 검색하는 아형. HR+/HER2+는 ESMO 전이성 지침의 HER2 양성 장에서 다루고(1·2차가 항HER2 순서,
# 내분비는 항HER2에 곁들이는 선택지) 그래서 항암 차수로 찾는다. 급여 행은 두 차수 모두에서 찾는다
HR_POSITIVE = ("HR+/HER2-",)
LINE_ORDER = ["1L", "2L", ">=3L"]
# 심평원 차수 간주 규칙 (confirmed_state items.deemed_lines). met이면 그 계열 급여 행을 한 차수 위까지 찾는다.
# 예: 보조 내분비요법 중 재발(DEEM-ENDO-ADJ-1Y)이면 내분비 1차 시점에 공고의 '2차 이상' 내분비 요법이 급여다 (VC-0103).
# 어느 약에 적용되는지(약제별 +1)는 D·B가 판정한다. C는 해당할 수 있는 행을 빠뜨리지 않게 넓게 찾기만 한다
DEEMED_ENDOCRINE = ("DEEM-ENDO-ADJ-1Y",)
DEEMED_CHEMO = ("DEEM-ANTHRA-TAXANE", "DEEM-SG-1Y", "DEEM-HER2ADC-6M")
HER2_POSITIVE = ("HR+/HER2+", "HR-/HER2+")
# confirmed_state의 마커 이름 → biomarker_record 레코드 이름. gBRCA·sBRCA는 하나로 확정되므로 1·2 두 레코드로 펴서
# 기존 태그 규칙(TAG_NEGATIVE_WHEN: gBRCA1·gBRCA2 모두 음성이어야 gBRCA 음성)을 그대로 쓴다
MARKER_RECORDS = {"gBRCA": ("gBRCA1", "gBRCA2"), "sBRCA": ("sBRCA1", "sBRCA2")}
_MARKER_TAG = {marker_status: tag for tag, marker_status in TAG_TO_MARKER.items()}


def is_confirmed_state(data) -> bool:
    return isinstance(data, dict) and isinstance(data.get("items"), dict) and "decision_context" in data


def _confirmed(items: dict, key: str):
    item = items.get(key)
    return item.get("confirmed") if isinstance(item, dict) else None


def _next_line(line):
    return LINE_ORDER[min(LINE_ORDER.index(line) + 1, len(LINE_ORDER) - 1)] if line in LINE_ORDER else line


def _neoadjuvant_trastuzumab(items: dict) -> bool:
    """HER2 양성이고 선행요법에 trastuzumab을 받았는가. 수술 후 trastuzumab ± pertuzumab은 받은 선행 요법의 급여 행으로
    인정된다 (공고 9장 1. 가., D #184: bc-neo-her2pos-r01~r06에 phase adjuvant 인정 요법). 그래서 수술 후 결정이어도
    선행 행을 함께 찾는다 (VC-0105·0120. 2026-11-30까지는 화면 2 post_neo_rows가 대신 붙였다, #184 C 요청)."""
    if _confirmed(items, "subtype") not in HER2_POSITIVE:
        return False
    return any(regimen.get("setting") == "neoadjuvant"
               and "trastuzumab" in {str(d).lower() for d in regimen.get("drugs") or []}
               for regimen in _confirmed(items, "prior_regimens") or [])


def decision_lines(items: dict) -> dict:
    """검색에 쓸 차수. confirmed_state는 전이성 차수를 고식적 내분비·항암으로 나눠 확정한다 (심평원 투여단계).
    → {"guideline": [주 검색 차수, (추가 검색 차수)], "reimbursement": [급여 행을 찾을 차수들]}
    - 조기: setting.phase (neoadjuvant / adjuvant). HER2 양성이 선행 trastuzumab 뒤 수술 후 결정이면 급여는 선행 행도 찾는다
    - 전이성 HR+/HER2-: 내분비 차수 (ESMO 호르몬 양성 장의 1·2·3차는 내분비 기반 치료 순서). 내분비를 더 쓰지 않으면
      (not_applicable) 항암 차수. 두 차수가 다르면 항암 차수로도 한 번 더 찾는다
    - 전이성 HER2 양성(HR+/HER2+ 포함)·TNBC: 항암 차수
    - 급여: 위 차수들 + 간주 규칙이 met인 계열의 한 차수 위
    - classes: 이번 결정의 치료 계열 (HR+/HER2- 내분비 결정이면 Hormone Therapy, 그 밖은 항암·항HER2)"""
    disease = _confirmed(items, "setting.disease")
    if disease != "metastatic":
        phase = _confirmed(items, "setting.phase")
        reimbursement = [phase] if phase else [None]
        if phase == "adjuvant" and _neoadjuvant_trastuzumab(items):
            reimbursement.append("neoadjuvant")
        return {"guideline": [phase or "unknown"], "reimbursement": reimbursement}
    subtype = _confirmed(items, "subtype")
    endo = _confirmed(items, "setting.line_endocrine")
    chemo = _confirmed(items, "setting.line_chemo")
    endo = endo if endo in LINE_ORDER else None
    chemo = chemo if chemo in LINE_ORDER else None
    if subtype in HR_POSITIVE and endo:
        guideline = [endo] + ([chemo] if chemo and chemo != endo else [])
    else:
        guideline = [chemo or endo or "unknown"]
    deemed = _confirmed(items, "deemed_lines") or {}
    # HER2 양성에서 보조 항HER2 종료 6개월 안 재발(심평원 DEEM-HER2ADC-6M met)은 ESMO도 2차 선택지를 권한다
    # (her2-1l-b8e579 "within 6-12 months of completing adjuvant", VC-0112). 지침도 한 차수 위로 한 번 더 찾는다
    if (subtype in HER2_POSITIVE and chemo and deemed.get("DEEM-HER2ADC-6M") == "met"
            and _next_line(chemo) not in guideline):
        guideline.append(_next_line(chemo))
    reimbursement = []
    for line, rules in ((endo, DEEMED_ENDOCRINE), (chemo, DEEMED_CHEMO)):
        if not line:
            continue
        reimbursement.append(line)
        if any(deemed.get(rule) == "met" for rule in rules):
            reimbursement.append(_next_line(line))
    reimbursement = list(dict.fromkeys(reimbursement)) or [guideline[0] if guideline[0] != "unknown" else None]
    # 이번 결정의 치료 계열 (연결되지 않은 급여 행을 늘어놓는 순서에 쓴다): HR+에서 내분비 차수를 고르면 내분비요법
    classes = ["Hormone Therapy"] if subtype in HR_POSITIVE and endo else ["Chemotherapy", "HER2-targeted Therapy"]
    return {"guideline": guideline, "reimbursement": reimbursement, "classes": classes}


# ESMO 근거 범위 밖: 전이가 없는 국소 재발인데 재발 부위를 수술하지 않았거나, 수술 전·수술 예정이거나, 고식 목적이면
# (recurrence_type locoregional_other. 수술 전·예정은 A #150부터 이 값), ESMO EBC 2024·MBC 2026 어디에도 약물 치료 권고가 없다 (C 청크에서 inoperable·locoregional
# recurrence·chest wall 검색, 2026-11-10). 지금 차수 규칙으로는 원발 병리 때문에 '보조'가 되어 원발암 보조 권고가 근거로
# 붙었다. v0.1은 지침을 넘기지 않고 범위 밖으로 둔다 (B 후처리가 지침 없음 → out_of_scope). 급여는 공고 '재발성' 고식
# 행이라 지금 급여 검색(병기·보조 차수)으로는 맞는 행을 고를 수 없어 함께 비운다 (팀 결정 2026-11-11, PR #143 C 검토).
# 수술 불가 3기는 ESMO EBC가 국소진행성을 선행요법으로 다루므로 그대로 찾는다
OUT_OF_SCOPE_LOCOREGIONAL = ("ESMO 근거 범위 밖: 원격 전이 없는 국소 재발의 고식 치료 "
                             "(재발 부위 수술 안 함, 수술 전·수술 예정, 또는 고식 목적)")


def out_of_scope_reason(confirmed_state: dict):
    """confirmed_state가 C 검색 범위 밖이면 그 이유 문장, 아니면 None. retrieve_for_recommend는 이때 빈 목록을 돌려준다."""
    if not is_confirmed_state(confirmed_state):
        return None
    items = confirmed_state.get("items") or {}
    # A #153(2026-11-16)부터 같은 환자는 setting.phase = palliative로도 온다. 의사가 둘 중 하나만 고쳐도 범위 밖으로 본다
    # (phase palliative를 decision_lines가 받으면 'palliative' 차수로 검색해 모든 차수 권고가 감점되는 엉뚱한 목록이 된다)
    if _confirmed(items, "setting.disease") != "metastatic" and (
            _confirmed(items, "recurrence_type") == "locoregional_other"
            or _confirmed(items, "setting.phase") == "palliative"):
        return OUT_OF_SCOPE_LOCOREGIONAL
    return None


def from_confirmed_state(confirmed_state: dict):
    """confirmed_state → (biomarker_record 꼴의 레코드, 환자 정보, 차수). 검색 코드는 그대로 쓰고 입력만 바꾼다.
    읽는 값은 items.*.confirmed뿐이다 (system·previous는 보지 않는다)."""
    items = confirmed_state.get("items") or {}
    subtype = _confirmed(items, "subtype")
    disease = _confirmed(items, "setting.disease")
    lines = decision_lines(items)
    records = []
    for marker, item in (items.get("markers") or {}).items():
        status = item.get("confirmed") if isinstance(item, dict) else None
        if status is None:
            continue
        for name in MARKER_RECORDS.get(marker, (marker,)):
            tag = _MARKER_TAG.get(f"{name}:{status}")
            records.append({"marker": name, "status": status, "rag_tags": [tag] if tag else []})
    record = {"subtype": subtype, "setting": {"disease": disease, "line": lines["guideline"][0]}, "records": records}

    subclasses, classes = [], []
    if disease == "metastatic":  # 이전 치료는 전이성 차수 권고를 가르는 데만 쓴다 (patient_from_state와 같은 규칙)
        known = {s for _, s in _drug_classes().values() if s}
        for regimen in _confirmed(items, "prior_regimens") or []:
            # HR+/HER2-는 보조·선행 항암을 넣지 않는다. ESMO 호르몬 양성 장의 '이전 ChT'는 전이 후 항암이라, 넣으면 질의에
            # "after … chemotherapy"가 붙어 고식 항암이 없는 환자에게 "ChT 1차례 이상 뒤" 권고가 끌려오고 "이전 ChT 없음" 권고
            # (luminal-3l-b023e3)가 후보에서 밀렸다 (VC-0113, 2026-11-03). 보조 내분비요법(재발 시점 갈림길), HER2 양성·TNBC의
            # 보조 항암·항HER2·면역항암(재발 시점과 이전 노출로 권고가 갈림)은 그대로 둔다
            if (subtype in HR_POSITIVE and regimen.get("setting") in ("adjuvant", "neoadjuvant")
                    and regimen.get("drugs")
                    and all(_drug_classes().get(d, ("", ""))[0] == "Chemotherapy" for d in regimen["drugs"])):
                continue
            for value in regimen.get("subclasses") or []:
                if value in SKIP_CLASSES:
                    continue
                target = subclasses if value in known else classes
                if value not in target:
                    target.append(value)
    pcr = _confirmed(items, "pcr")
    relapse = _confirmed(items, "endocrine_relapse_12m")
    # 조기 고위험은 ESMO 기준(esmo)으로 본다. esmo가 unknown이어도 심평원 기준(hira)이 yes면 ESMO 기준도 만족한다
    # (ESMO 기준 = 심평원 기준 + Ki-67 20% 이상, schemas/confirmed_state.json)
    crisis = _confirmed(items, "visceral_crisis")
    contraindicated = _confirmed(items, "contraindicated_classes") or []  # 2026-10-22 추가 선택 항목, 의사가 약 계열로 확정  # 2026-10-22 추가 선택 항목. 없으면 질의에 넣지 않는다
    risk = _confirmed(items, "high_risk_early") or {}
    high_risk = risk.get("esmo") if risk.get("esmo") in ("yes", "no") else ("yes" if risk.get("hira") == "yes" else None)
    # de novo(진단 시부터 전이성): 재발이 없었거나 무병 기간이 해당 없음 (confirmed_state에 진단 시 범주 칸이 없다)
    de_novo = disease == "metastatic" and (_confirmed(items, "recurrence_type") == "none"
                                          or _confirmed(items, "dfi_days") == "not_applicable")
    patient = {
        "metastatic_sites": _confirmed(items, "metastatic_sites") or [],
        # 폐경 상태는 호르몬 수용체 양성(HR+/HER2-, HR+/HER2+)일 때만 쓴다. ESMO에서 폐경이 가르는 권고는 내분비요법·OFS·
        # 보조 bisphosphonate뿐이다. A #201부터 화면 1이 모든 아형에 폐경을 저장해, TNBC·HR-/HER2+ 질의에도 'pre- and
        # perimenopausal'이 붙고 'TNBC MBC' 같은 아형 표현이 빠졌다 (VC-0115·0118 등 17건, 2026-12-04)
        "menopausal_status": (_confirmed(items, "menopausal_status")
                              if subtype in HR_POSITIVE + ("HR+/HER2+",) else None),
        "pcr": pcr if pcr in ("yes", "no") else None,
        "stage_at_diagnosis": "metastatic" if de_novo else None,
        "prior_subclasses": subclasses,
        "prior_classes": classes,
        "endocrine_relapse_12m": relapse if relapse in ("yes", "no") else None,
        "high_risk_early": high_risk if disease != "metastatic" else None,
        "visceral_crisis": crisis if disease == "metastatic" and crisis in ("yes", "no") else None,
        "contraindicated": "present" if disease == "metastatic" and contraindicated else None,
        # 전이 후 고식 항암을 받았는가: 고식 항암 차수가 1L이면 아직 없음, 2L 이상이면 있음 (보조·선행 항암은 세지 않는다)
        "prior_metastatic_chemo": ({"1L": "no", "2L": "yes", ">=3L": "yes"}.get(_confirmed(items, "setting.line_chemo"))
                                   if disease == "metastatic" else None),
        **_early_history(items, disease),
        "clinical_stage": _clinical_stage(items, disease),
        # HER2 양성 전이성: 보조 항HER2 종료 6개월 안 재발인가 (심평원 DEEM-HER2ADC-6M). no면 ESMO의 '보조 종료 6-12개월 안 재발'
        # 권고를 감점한다 (VC-0110: 5년 전 보조 trastuzumab인데 그 권고가 1위)
        "her2_adjuvant_relapse": ({"met": "yes", "not_met": "no"}.get((_confirmed(items, "deemed_lines") or {})
                                                                      .get("DEEM-HER2ADC-6M"))
                                  if disease == "metastatic" and subtype in HER2_POSITIVE else None),
        # 분자 아형 (B 확정값 molecular_subtype, 2026-11-18): ESMO EBC는 Luminal A-like / B-like로 항암 여부가 갈린다
        # (그림 5, hrpos-941c55·ca0c8d). 반대쪽 경로·권고를 감점한다 (B #160 요청: Luminal A로 바꿔도 LLM이 항암을 빼지 않음)
        "luminal": _luminal(_confirmed(items, "molecular_subtype")),
    }
    return record, patient, lines


def _luminal(value):
    """molecular_subtype 확정값 → "A" / "B" / None. Luminal B(HER2 negative)·Luminal B(HER2 positive)는 모두 B."""
    value = str(value or "")
    if value.startswith("Luminal A"):
        return "A"
    if value.startswith("Luminal B"):
        return "B"
    return None


def _clinical_stage(items: dict, disease):
    """조기·국소 진행성의 임상 병기 표현 (예: 'cT2 node-positive stage II'). ESMO EBC 권고는 'cT2-4 N0 or any N-positive
    (stage II-III)'처럼 병기로 갈린다. 지금은 ER 저발현 환자의 TNBC 추가 검색 질의에만 쓴다 (VC-0124). 전이성이면 None."""
    if disease == "metastatic":
        return None
    t, n, group = (_confirmed(items, k) for k in ("stage.t", "stage.n", "stage.group"))
    parts = []
    if isinstance(t, str) and t[:2] in ("T1", "T2", "T3", "T4"):
        parts.append("c" + t)
    if n in ("positive", "negative"):
        parts.append("node-" + n)
    if isinstance(group, str) and group[:1] == "I":
        roman = group.rstrip("ABC")
        if roman in ("I", "II", "III"):
            parts.append("stage " + roman)
    return " ".join(parts) or None


def _early_history(items: dict, disease) -> dict:
    """조기 보조 결정에서 선행요법을 받았는가(neoadjuvant_received)와 (선행·보조) 면역항암을 받았는가(ici_received).
    ESMO EBC 권고는 '수술 먼저'와 '선행 뒤 잔존·pCR', '면역항암을 받지 않은 잔존'으로 갈린다. 보조 결정이 아니면 둘 다 None."""
    if disease == "metastatic" or _confirmed(items, "setting.phase") != "adjuvant":
        return {"neoadjuvant_received": None, "ici_received": None}
    regimens = [r for r in _confirmed(items, "prior_regimens") or [] if r.get("setting") in ("neoadjuvant", "adjuvant")]
    neo = "yes" if any(r.get("setting") == "neoadjuvant" for r in regimens) else "no"
    ici = any("immune_checkpoint_inhibitor" in (r.get("subclasses") or []) for r in regimens)
    return {"neoadjuvant_received": neo, "ici_received": "yes" if ici else ("no" if neo == "yes" else None)}


# 급여 검색용 내분비요법 풀기 (D 요청 2026-11-03, VC-0119): ESMO 권고는 내분비요법을 "ET"·"endocrine therapy"로만 적는 일이
# 많아(연장 ET cca75c, 항암 후 ET ca0c8d) 청크 drugs가 비고, 그 약(AI·tamoxifen·LHRH)의 급여 행을 찾지 못했다.
# 청크 drugs에는 넣지 않는다 (넓은 계열은 B가 후처리에서 다룬다, 2026-11-02 결정). 급여 행을 찾을 때만 HR 양성 환자에게
# AI·tamoxifen·toremifene, 전이성이면 fulvestrant, 폐경 전·이행기면 LHRH 작용제를 더한다
ENDOCRINE_TERM = re.compile(r"(?<![A-Za-z])ET(?![A-Za-z])|endocrine therapy|endocrine-based therap", re.IGNORECASE)
ENDOCRINE_SUBCLASSES = ("AI_nonsteroidal", "AI_steroidal", "SERM")


CHEMO_TERM = re.compile(r"(?<![A-Za-z])ChT(?![A-Za-z])|chemotherapy", re.IGNORECASE)


def chemo_class_only(chunk: dict) -> bool:
    """권고 본문이 항암을 'ChT'·'chemotherapy'로만 말하고 drugs에 세포독성 항암제가 하나도 없는가 (급여 항암 행을 행 단위로 찾을 때)."""
    text = (chunk.get("text") or "").split(" Footnotes: ", 1)[0]
    if not CHEMO_TERM.search(text):
        return False
    return not any(_drug_classes().get(d, ("", ""))[0] == "Chemotherapy" for d in chunk.get("drugs") or [])


def endocrine_drugs(text: str, subtype, disease, menopausal_status) -> list[str]:
    """권고 본문이 내분비요법을 계열 이름으로만 말하면 급여 검색에 쓸 내분비 약 목록. HR 양성이 아니면 빈 목록."""
    if subtype not in ("HR+/HER2-", "HR+/HER2+") or not ENDOCRINE_TERM.search(text.split(" Footnotes: ", 1)[0]):
        return []
    subclasses = list(ENDOCRINE_SUBCLASSES)
    if menopausal_status in ("premenopausal", "perimenopausal"):
        subclasses.append("LHRH_agonist")
    names = [name for name, (_, sub) in _drug_classes().items() if sub in subclasses and "nos" not in name.split()]
    if disease == "metastatic":  # SERD 중 fulvestrant만 (elacestrant·imlunestrant는 ESR1 변이 권고가 이름으로 적는다)
        names.append("fulvestrant")
    return names


class OldInputWarning(UserWarning):
    """retrieve_for_recommend를 옛 방식(patient_state + biomarker_record)으로 불렀다."""


OLD_INPUT_MESSAGE = ("retrieve_for_recommend(patient_state, biomarker_record)는 옛 방식이다. 재발 시점(endocrine_relapse_12m)·"
                     "결정 차수·장기 위기·금기 계열을 읽지 못해 지침 순위가 틀릴 수 있다 (VC-0103: 1위가 12개월 넘어 재발 갈래). "
                     "의사 확정값 confirmed_state 하나로 부르세요 (src/input/script/confirmed.py가 초안을 만든다)")


def retrieve_for_recommend(state: dict, biomarker_record: dict = None, as_of=None, top_k: int = 5,
                           extra_top_k: int = 3, algorithm_top_k: int = 2, reimbursement_per_drug: int = 5,
                           rerank: bool = True, with_reimbursement_only: bool = False):
    """→ (지침 청크 목록, 급여 청크 목록). 둘 다 schemas/chunk.json 형식에 검색 정보(score, parent 등)를 더한 것.
    state: confirmed_state 하나 (biomarker_record 없이), 또는 옛 방식의 patient_state (+ biomarker_record).
    as_of: 급여 판정 기준일. confirmed_state면 비울 때 confirmed_at의 날짜를 쓴다.
    지침: 주 검색 top_k개 + 추가 검색 각 extra_top_k개 (부위별·de novo, 전이성 HR+/HER2-의 항암 차수) + 알고리즘 그림 경로
    algorithm_top_k개 (중복 없이, 주 검색이 앞). 알고리즘 경로의 약은 급여 검색에 쓰지 않는다 (권고에 이미 있고, 다음 차수
    약까지 들어 있다). 급여: 지침 권고의 약마다, 급여 차수(decision_lines)마다 맞는 행 reimbursement_per_drug개까지
    (현재 병기 범주·차수로 거름, as_of 기준 시행 중인 행만). 조건 판정은 D·B가 한다.
    with_reimbursement_only=True면 세 번째 목록을 더해 (지침, 급여, 연결되지 않은 급여 행)을 돌려준다: 같은 병기·차수·아형의
    급여 행 중 이번에 찾은 지침 권고의 약으로 찾지 못한 것 (search_reimbursement_rows). ESMO 권고가 아예 없는 요법만이
    아니라 다른 차수 권고의 약도 들어간다. 이번 결정의 치료 계열(decision_classes) 행이 앞에 온다.
    개수가 많아(VC-0103 기준 57행) 화면에 낼 때는 B의 조건 판정을 거친다 (팀 회의 2026-10-21)."""
    from .reimbursement_search import search_reimbursement, search_reimbursement_rows
    from .searcher import search_guidelines

    if biomarker_record is None:
        if not is_confirmed_state(state):
            raise TypeError("confirmed_state 하나 또는 (patient_state, biomarker_record)를 넘기세요.")
        if out_of_scope_reason(state):  # 범위 밖이면 빈 목록 (B는 지침 없음 → out_of_scope)
            warnings.warn(out_of_scope_reason(state), stacklevel=2)
            return ([], [], []) if with_reimbursement_only else ([], [])
        biomarker_record, patient, lines = from_confirmed_state(state)
        as_of = as_of or (state.get("confirmed_at") or "")[:10] or None
    else:
        warnings.warn(OLD_INPUT_MESSAGE, OldInputWarning, stacklevel=2)
        setting = biomarker_record.get("setting") or {}
        patient = patient_from_state(state, setting.get("disease"))
        lines = {"guideline": [setting.get("line")], "reimbursement": [setting.get("line")]}
    disease = (biomarker_record.get("setting") or {}).get("disease")

    guideline, seen = [], set()
    main = search_args(biomarker_record, top_k=top_k, **patient)
    extras = extra_search_args(biomarker_record, top_k=extra_top_k, **patient)
    # 결정 갈래 검색(고식 항암 뒤 HR+/HER2- 3차 이후의 'ChT 1차례 이상 뒤')은 이번 결정에 가장 맞는 권고라 주 검색보다 앞에 둔다
    # (VC-0114: 주 질의가 부위·이전 치료 표현에 밀려 sacituzumab·Dato-DXd가 10·11위). 다른 환자에게는 이 검색이 없다
    branch = [a for a in extras if a.get("query_text") == PRIOR_CHEMO_QUERY]
    searches = branch + [main] + [a for a in extras if a not in branch]
    for line in lines["guideline"][1:]:  # 전이성 HR+/HER2-에서 내분비·항암 차수가 다르면 항암 차수 권고도 찾는다
        searches.append({**main, "line": line, "top_k": extra_top_k})
    if algorithm_top_k:
        searches.append({**main, "top_k": algorithm_top_k, "chunk_kind": "algorithm"})
    for args in searches:
        for chunk in search_guidelines(**{**args, "with_parent": True, "rerank": rerank}):
            if chunk["chunk_id"] not in seen:
                guideline.append(chunk)
                seen.add(chunk["chunk_id"])

    drugs = []
    for chunk in guideline:
        if chunk.get("chunk_kind") == "algorithm":
            continue
        drugs += [d for d in chunk.get("drugs") or [] if d not in drugs]
        drugs += [d for d in endocrine_drugs(chunk.get("text", ""), biomarker_record.get("subtype"), disease,
                                             patient.get("menopausal_status")) if d not in drugs]
    reimbursement, seen = [], set()
    for drug in drugs:
        for line in lines["reimbursement"]:
            for row in search_reimbursement([drug], setting=disease, line=line, as_of=as_of,
                                            top_k=reimbursement_per_drug, known_drugs=drugs):
                if row["chunk_id"] not in seen:
                    reimbursement.append(row)
                    seen.add(row["chunk_id"])
    # 'ChT'·'chemotherapy'로만 적힌 권고(장기 부전 임박 ChT 5c55b4, 항암 후 ET ca0c8d, TNBC 항암 725b0b 등)는 drugs에 항암제가
    # 없어 급여 항암 행을 찾지 못했다 (D 요청 2026-11-04: VC-0126 급여 0행, VC-0121 선행 항암 행 없음, VC-0118 보조 항암 행 없음).
    # 그런 권고가 있으면 같은 병기·차수·아형의 급여 행 중 약이 모두 항암제인 행(세포독성 항암 요법)을 더한다. 약 하나씩 풀면
    # 항암제 20여 개 × 차수만큼 검색해야 하고 표적·면역 병용 행까지 딸려 와서, 행 단위로 고른다. 청크 drugs는 그대로
    if any(c.get("chunk_kind") != "algorithm" and chemo_class_only(c) for c in guideline):
        for row in search_reimbursement_rows(setting=disease, lines=lines["reimbursement"],
                                             subtype=biomarker_record.get("subtype"), as_of=as_of, exclude_ids=seen,
                                             prefer_classes=("Chemotherapy",), with_parent=True):
            if row.get("drug_classes") and set(row["drug_classes"]) == {"Chemotherapy"}:
                reimbursement.append({**row, "matched_by": "ChT"})
                seen.add(row["chunk_id"])
    reimbursement = _post_neoadjuvant_rows_only(reimbursement, lines)
    if not with_reimbursement_only:
        return guideline, reimbursement
    only = search_reimbursement_rows(setting=disease, lines=lines["reimbursement"],
                                     subtype=biomarker_record.get("subtype"), as_of=as_of, exclude_ids=seen,
                                     prefer_classes=lines.get("classes", ()))
    return guideline, reimbursement, _post_neoadjuvant_rows_only(only, lines)


def _post_neoadjuvant_rows_only(rows: list[dict], lines: dict) -> list[dict]:
    """수술 후 결정에 선행 행을 더한 경우(_neoadjuvant_trastuzumab), 선행 차수로만 찾힌 행은 trastuzumab이 든 행만 남긴다.
    선행 차수 검색에 지침 권고의 항암제(docetaxel·paclitaxel 등)도 쓰여 HER2 음성 선행 항암 행(bc-neo-her2neg-*)까지
    딸려 왔다 (PC check_case VC-0105·0120, 2026-12-02). 수술 후 이어 쓰는 항HER2 요법만 받은 선행 행으로 인정된다"""
    if lines["guideline"][:1] != ["adjuvant"] or "neoadjuvant" not in lines["reimbursement"]:
        return rows
    def keep(row):
        row_lines = row.get("line") or []
        if isinstance(row_lines, str):
            row_lines = [row_lines]
        if "adjuvant" in row_lines or "any" in row_lines or not row_lines:
            return True
        return "trastuzumab" in (row.get("drugs") or [])
    return [r for r in rows if keep(r)]

"""화면 1 처방 조건 확인 로컬 서버. team_project 폴더에서:

    python -m src.app.script.screen1                 # http://127.0.0.1:8501
    python -m src.app.script.screen1 --port 8600 --cases tests/fixtures/virtual_charts
    python -m src.app.script.screen1 --cases data/virtual_hospital/tcga/charts data/virtual_hospital/tcga_recur/charts \
        data/virtual_hospital/local/bcnb/charts                     # 가상 병원 환자 (여러 폴더)
    python -m src.app.script.screen1 --db --llm-host http://127.0.0.1:11435   # 가상 병원 DB에 요청 (db build 먼저)
    python -m src.app.script.screen1 --db --host 0.0.0.0   # 같은 망의 다른 PC에서 http://<이 PC IP>:8501 로 접속

화면 규격 (사용자 결정 2026-11-02, notes/ui_design_2026-10-21.md §4를 바꿈):
- 병리 판정(T·N·병기, ER 판정)은 보고서가 나오기 전에 끝난 일이라 화면 1에서 다시 고르지 않는다.
  화면 1은 "보고서를 처방 규칙의 값으로 옮긴 결과"를 확인하고 빈칸을 채운 뒤 처방 추천(화면 2)으로 넘긴다.
- 초진·재진으로 화면을 나누지 않는다. 모든 환자가 같은 칸 목록을 보고, 이번 결정 단계·아형에 맞지 않는 칸은
  숨기지 않고 "판정 해당 없음"으로 잠가 보여준다 (빠진 칸 없이 훑어볼 수 있게).
- 왼쪽: 검사 결과 원문. 오른쪽 세 묶음:
    A 처리해야 처방 가능  필수인데 빈 칸, 판정 불가(unknown), 값 충돌. 값을 골라야 넘어간다
    B 규칙 판정값          아형·HER2 저발현·병기 범주·치료 단계·재발 고위험군·차수 등 우리 규칙이 만든 값과 의사 판단 칸.
                           칸마다 확인 (전체 확인 가능), 바꾸면 사유
    C 보고서 값            T·N·병기군·림프절 수·등급 등 원문 그대로. 고르지 않고, 추출 오류일 때만 [고치기]

- 표준 라이브러리만 쓴다. 환자 정보가 들어가므로 기본은 127.0.0.1(이 PC)에만 연다. --host 0.0.0.0이면 같은 망의
  다른 PC에서도 열린다 (2026-12-02, 팀원 확인용). 로그인이 없으니 팀만 있는 망에서 쓰는 동안만 열고, 인터넷에는 열지 않는다
  (차트 글은 이 PC와 로컬 모델 밖으로 나가지 않는다는 원칙, BCNB 파생 자료 재배포 금지).
- 서버는 상태를 갖지 않는다. 화면이 초안을 들고 있고, 칸을 바꿀 때마다 /api/set이 새 초안을 돌려준다.
  확정값 계산은 모두 src/input/script/confirmed.py가 한다.
- 각 모듈의 공개 함수만 부른다: A pipeline.split (문서 나누기), A confirmed.*, B assess()·subtype_of().
- 사례 폴더: <cases>/<case>/chart.txt + expected/patient_state.json. biomarker_record.json이 같은 폴더에 있으면 그것을 읽고,
  없으면 B의 assess()를 부른다. 사례 이름은 patient_ref (가상 병원 재발 장면은 VH-T0043-R).
- 차트 받는 곳 (src/app/script/sources.py): 사례 폴더 (--cases) 또는 가상 병원 DB (--db). DB는 병원 DB에 차트를
  요청하는 그림이다: 식별 정보와 그 외래 날까지의 문서만 받고, 정답 JSON은 정답 방식에서만 따로 꺼낸다.
- 입력값 (위 선택): 정답 = 미리 만든 정답 patient_state (B·C·D만 시험할 때). 입력 모듈 LLM = 받은 차트를 입력 모듈
  (비식별화 → 문서마다 LLM 추출 → 정리)에 넣어 지금 만든다. 읽는 동안 "문서 2/4 읽는 중"을 보여 주고,
  결과는 <app>/extracted/<사례>/에 둔다 (다시 읽기 가능). 입력 모듈 LLM도 --llm-host로 연다.
- 찾기: 위 칸에 환자 번호(차트 등록번호, 또는 VH-T0043·VC-0103 같은 가상 번호)나 환자 이름을 넣는다. 차트 식별줄에서 읽는다.
  같은 환자의 장면이 여럿이거나 같은 이름이 여럿이면 목록에서 고른다.
- 확정 저장: data/input/confirmed/<patient_ref>/v<n>.json (git에 올라가지 않음). 해당 없는 선택 칸은 저장하지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import socket
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from src.app.script import screen2 as s2
from src.app.script.records import DbStore, FileStore
from src.app.script.sources import Extractor, FolderSource, HospitalDbSource
from src.input.script import confirmed as c
from src.input.script.pipeline import NO_SURGERY_NEO, split

ROOT = c.ROOT
HTML = Path(__file__).resolve().parents[1] / "html" / "screen1.html"
HTML2 = Path(__file__).resolve().parents[1] / "html" / "screen2.html"
DEFAULT_CASES = ROOT / "tests" / "fixtures" / "virtual_charts"
RECORDS_DB = "hospital_records.db"                          # 확정값 저장 DB (--records)
FIELD_VOCAB = ROOT / "data" / "dictionaries" / "field_vocab.csv"

HR_POS = ("HR+/HER2-", "HR+/HER2+")
HER2_NEG = ("HR+/HER2-", "TNBC")
MET = "metastatic"
# 화면에 칸이 없지만 확정 파일에서 해당 없으면 비우는 칸 (2026-12-07 A 결정: 차수 간주는 차수 칸의 근거로만 보이고,
# 장기 위기는 질문지에 들어가지 않아 고르지 않는다). 값은 시스템 값 그대로 저장된다
HIDDEN_ROWS = [
    ("deemed_lines", "rule", lambda x: x["dis"] == MET, "전이성에서만", False),
    ("visceral_crisis", "judge", lambda x: x["dis"] == MET, "전이성에서만", False),
]
# 오른쪽 칸 목록 (순서대로 보인다). (칸, 묶음 rule/judge/report, 적용 조건, 해당 없음 이유, 필수 여부)
# 적용 조건은 x = {"sub": 아형, "dis": 병기 범주, "phase": 치료 단계, "prior": 이전 요법 있음,
# "neo": 선행요법을 받음, "er": ER 판정,
# "rec": 재발 유형 시스템 값}을 받는다. None = 항상
ROWS = [
    ("subtype", "rule", None, "", True),
    ("molecular_subtype", "rule", lambda x: x["sub"] == "HR+/HER2-", "HR+/HER2-에서만 판정에 씀 (Luminal A/B 경로)", False),
    ("markers.ER", "rule", None, "", True),
    ("markers.PR", "rule", None, "", True),
    ("markers.HER2", "rule", None, "", True),
    ("markers.Ki-67", "rule", lambda x: x["sub"] == "HR+/HER2-", "HR+/HER2-에서만 판정에 씀", True),
    ("markers.gBRCA", "rule", lambda x: x["sub"] in HER2_NEG, "HER2 음성에서만 판정에 씀", True),
    # ER 저발현은 HR+로 보지만 TNBC에 준할지 논의되고, D가 PD-L1 행(4가-6)을 판정한다 (VC-0142)
    ("markers.PD-L1", "rule", lambda x: x["sub"] == "TNBC" or x["er"] == "low", "TNBC·ER 저발현에서만 판정에 씀", True),
    ("setting.disease", "rule", None, "", True),
    ("setting.phase", "rule", lambda x: x["dis"] != MET, "전이성은 고식적 치료", True),
    ("high_risk_early", "rule", lambda x: x["sub"] == "HR+/HER2-" and x["dis"] != MET and x["phase"] == "adjuvant",
     "HR+/HER2- 보조요법에서만 판정 (보조 abemaciclib)", True),
    ("dfi_days", "rule", lambda x: x["dis"] == MET and x["sub"] == "TNBC", "전이성 TNBC에서만", True),
    ("prior_regimens", "rule", lambda x: x["dis"] == MET or x["prior"], "이전 요법 없음", False),
    ("anthracycline_cumulative", "rule", lambda x: x["prior"], "이전 요법 없음", False),
    ("contraindicated_classes", "judge", None, "", False),
    # 차수·재발 칸은 이전 요법·누적 용량·금기 계열을 본 뒤에 고르도록 아래에 (2026-12-07 A 요청)
    ("setting.line_endocrine", "rule", lambda x: x["dis"] == MET or x["phase"] == "palliative", "전이성·국소 재발 고식에서만", True),
    ("setting.line_chemo", "rule", lambda x: x["dis"] == MET or x["phase"] == "palliative", "전이성·국소 재발 고식에서만", True),
    # 국소 재발도 재발 부위 수술(완치 목적 여부)을 확인한다 (공고 p.48 수술후보조)
    ("recurrence_type", "rule", lambda x: x["dis"] == MET or str(x["rec"]).startswith("locoregional"),
     "전이성·국소 재발에서만", False),
    ("endocrine_relapse_12m", "rule", lambda x: x["dis"] == MET and x["sub"] in HR_POS, "전이성 HR+에서만", True),
    # 모든 아형에 보인다: 보조 bisphosphonate(폐경 후)·질문지가 아형과 관계없이 읽는다. 필수는 HR+만 (스키마, 2026-12-03)
    ("menopausal_status", "report", None, "", False),
    # 병기는 임상(c)·병리(p)·선행 뒤(yp)를 따로 확정한다. 기준 T·N·크기(stage.t·n·size_mm)는 기준 칸에서 자동으로 채워
    # 화면에 따로 두지 않는다. 기준 칸이 필수다 (rows, 2026-12-03)
    ("stage.ct", "report", None, "", False),
    ("stage.cn", "report", None, "", False),
    ("stage.c_size_mm", "report", None, "", False),
    # 선행요법을 받은 환자의 수술 병기는 ypTNM이라 pT·pN·병리 크기는 늘 비어 있다 (2026-12-07)
    ("stage.pt", "report", lambda x: not x["neo"], "선행요법 뒤 수술 병기는 ypTNM 칸", False),
    ("stage.pn", "report", lambda x: not x["neo"], "선행요법 뒤 수술 병기는 ypTNM 칸", False),
    ("stage.p_size_mm", "report", lambda x: not x["neo"], "선행요법 뒤 수술 병기는 ypTNM 칸", False),
    ("stage.group", "report", None, "", True),
    ("stage.positive_ln_count", "report", None, "", True),
    ("stage.ypt", "report", lambda x: x["prior"] and x["dis"] != MET, "선행요법 뒤에만", False),
    ("stage.ypn", "report", lambda x: x["prior"] and x["dis"] != MET, "선행요법 뒤에만", False),
    ("stage.yp_size_mm", "report", lambda x: x["prior"] and x["dis"] != MET, "선행요법 뒤에만", False),
    ("grade", "report", None, "", True),
    ("pcr", "report", lambda x: x["prior"] and x["dis"] != MET, "선행요법 뒤에만", False),
    ("metastatic_sites", "report", lambda x: x["dis"] == MET, "전이성에서만", True),
    ("histology", "report", None, "", False),
    ("sex", "report", None, "", False),
    ("age_at_diagnosis", "report", None, "", False),
    # 급여 행마다 진단 시 나이와 기준일 나이를 따로 본다. 진단 시 나이를 고치면 기준일 나이도 확인하게 옆에 둔다 (D #211)
    ("age_at_index", "report", None, "", False),
    ("ecog", "report", None, "", False),
    ("comorbidities", "report", None, "", False),
]
# 화면에서 늘 필수인 기준 병기 칸 (예전 ROWS의 stage.t·stage.n 필수). 값은 기준(c/p) 칸에서 오므로 그 칸을 필수로 보인다
STAGE_REQUIRED = ("stage.t", "stage.n")
# 값 충돌이 난 patient_state 칸 → 확정 칸 (A 묶음으로 올린다)
CONFLICT_ITEM = {"proliferation.ki67_percent": "markers.Ki-67", "receptors.er_percent": "markers.ER",
                 "receptors.pr_percent": "markers.PR", "receptors.her2_ihc": "markers.HER2", "receptors.her2_ish": "markers.HER2",
                 "receptors.pdl1": "markers.PD-L1", "patient.menopausal_status": "menopausal_status", "diagnosis.grade": "grade",
                 "stage.positive_ln_count": "stage.positive_ln_count", "stage.group": "stage.group"}

LABELS = {
    "grade": "등급", "stage.t": "T", "stage.n": "림프절 (N)", "stage.group": "병기군", "stage.positive_ln_count": "양성 림프절 수",
    "setting.disease": "병기 범주", "setting.phase": "치료 단계", "subtype": "아형", "molecular_subtype": "분자 아형 (Luminal)", "menopausal_status": "폐경",
    "metastatic_sites": "전이 부위", "high_risk_early": "재발 고위험군", "stage.size_mm": "종양 크기 (mm)", "operable": "수술 가능",
    "pcr": "pCR", "setting.line_endocrine": "고식적 내분비 차수", "setting.line_chemo": "고식적 항암 차수",
    "prior_regimens": "이전 요법", "endocrine_relapse_12m": "보조 ET 중·12개월 내 재발", "dfi_days": "무병 기간 (일)",
    "recurrence_type": "재발 유형", "deemed_lines": "심평원 차수 간주", "anthracycline_cumulative": "anthracycline 누적",
    "visceral_crisis": "장기 위기", "contraindicated_classes": "금기 약 계열", "age_at_index": "기준일 나이",
    "sex": "성별", "age_at_diagnosis": "진단 시 나이", "histology": "조직형", "ecog": "ECOG",
    "stage.ypt": "선행 뒤 ypT", "stage.ypn": "선행 뒤 림프절 (ypN)", "stage.yp_size_mm": "선행 뒤 잔존 크기 (mm)",
    "stage.ct": "임상 T (cT)", "stage.cn": "임상 림프절 (cN)", "stage.c_size_mm": "임상 크기 (mm)",
    "stage.pt": "병리 T (pT)", "stage.pn": "병리 림프절 (pN)", "stage.p_size_mm": "병리 크기 (mm)", "comorbidities": "동반질환",
}
# 저장 코드 → 화면 표시. 칸별로 다르면 "칸:코드"
VALUE_LABELS = {
    "positive": "양성", "negative": "음성", "low": "저발현", "ultralow": "초저발현", "intermediate": "중간",
    "not_done": "미시행", "not_recorded": "기록 없음", "vus": "VUS", "unknown": "판정 불가", "retest_needed": "재검 필요",
    "yes": "예", "no": "아니오", "not_applicable": "해당 없음", "not_assessed": "평가 안됨",
    "early": "조기 (I~II)", "locally_advanced": "국소 진행성 (III)", "metastatic": "전이성 (IV)",
    "neoadjuvant": "선행요법", "adjuvant": "보조요법", "palliative": "고식요법", "premenopausal": "폐경 전", "postmenopausal": "폐경 후",
    "markers.ER:low": "저발현 (1~10%)", "markers.Ki-67:positive": "고증식 (20% 이상)", "markers.Ki-67:negative": "저증식",
    "markers.PD-L1:positive": "양성 (22C3 CPS 10 이상)", "stage.n:positive": "양성 (N1mi 이상)", "stage.n:negative": "음성 (N0)",
    "stage.n:not_assessed": "평가 안됨 (NX)", "stage.ypn:positive": "양성 (ypN1mi 이상)", "stage.ypn:negative": "음성 (ypN0)",
    "stage.ypn:not_assessed": "평가 안됨 (ypNX)", "stage.cn:positive": "양성 (cN1 이상)", "stage.cn:negative": "음성 (cN0)",
    "stage.cn:not_assessed": "평가 안됨 (cNX)", "stage.pn:positive": "양성 (pN1mi 이상)", "stage.pn:negative": "음성 (pN0)",
    "stage.pn:not_assessed": "평가 안됨 (pNX)", "stage.ct:not_assessed": "TX (평가 안됨)", "stage.pt:not_assessed": "TX (평가 안됨)", "female": "여성", "male": "남성", "stage.t:not_assessed": "TX (평가 안됨)", "grade:1": "1", "grade:2": "2", "grade:3": "3",
    "high_risk_early:unknown": "확인 필요", "met": "충족", "not_met": "불충족",
    "locoregional_curative": "국소 재발 (근치 수술)", "locoregional_other": "국소 재발 (그 밖)", "distant": "원격 전이",
    "none": "재발 없음", ">=3L": "3차 이상", "1L": "1차", "2L": "2차",
    "bone": "뼈", "liver": "간", "lung": "폐", "brain": "뇌", "skin": "피부", "distant_ln": "원격 림프절",
}
DOC_TYPES = {"progress_note": "경과기록", "pathology": "병리결과보고서", "molecular": "분자병리", "medication": "투약 기록",
             "radiology": "영상 판독"}
# ① 원문 칸 이름 (patient_state 경로). 없는 경로는 마지막 이름을 그대로 쓴다
PS_LABELS = {
    "diagnosis.diagnosis_date": "진단일", "diagnosis.histology": "조직형", "diagnosis.grade": "등급",
    "stage.ctnm": "cTNM", "stage.ptnm": "pTNM", "stage.yptnm": "ypTNM", "stage.group": "병기군",
    "stage.positive_ln_count": "림프절", "stage.metastatic_sites": "전이 부위", "stage.operable": "수술",
    "stage.pathologic_size_mm": "크기 (병리)", "stage.clinical_size_mm": "크기 (임상)",
    "receptors.er_percent": "ER", "receptors.pr_percent": "PR", "receptors.her2_ihc": "HER2 IHC",
    "receptors.her2_ish": "HER2 ISH", "receptors.pdl1": "PD-L1", "proliferation.ki67_percent": "Ki-67",
    "patient.gender": "성별", "patient.age": "나이", "patient.menopausal_status": "폐경", "patient.menopausal_basis": "폐경 근거",
    "patient.ecog": "ECOG", "patient.height_cm": "키", "patient.weight_kg": "몸무게",
    "neoadjuvant_response.pcr": "pCR", "neoadjuvant_response.rcb": "RCB", "recurrence.status": "재발",
    "patient.cardiac_history": "심장 병력", "patient.comorbidities": "동반질환", "patient.lvef_percent": "LVEF",
    "patient.visceral_crisis": "장기 위기", "patient.mediastinal_radiation": "종격동 방사선",
    "recurrence.recurrence_date": "재발일", "recurrence.recurrence_day": "재발일 (day)", "recurrence.metastasis_day": "전이일 (day)",
    "recurrence.metastatic_sites": "전이 부위", "recurrence.adjuvant_endocrine_end_date": "보조 ET 종료일",
    "recurrence.surgery": "재발 수술", "recurrence.surgery_intent": "재발 수술 목적",
}
GENE_RESULT = {"detected": "검출", "not_detected": "검출되지 않음"}
IMAGING = {"bone_scan": "뼈 스캔", "CT": "CT", "MRI": "MRI", "PET": "PET", "ultrasound": "초음파", "X-ray": "X선", "other": "기타"}
TREATMENT = {"neoadjuvant": "선행 투약", "adjuvant": "보조 투약", "palliative": "고식적 투약"}
CERTAINTY = {"confirmed": "확정", "suspected": "의심", "equivocal": "불확실"}
ALLRED_RE = re.compile(r"Allred\s+score", re.IGNORECASE)
SEX_AGE = {"patient.gender": 1, "patient.age": 2}
SEX_AGE_RE = re.compile(r"\b([FM])\s*/\s*(\d{1,3})\b")
DAY_PATHS = {"recurrence.recurrence_day", "recurrence.metastasis_day"}
DATE_RE = re.compile(r"\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}(?:\s*일)?")
SKIP_PS = {"stage.disease_extent"}   # 코드가 정한 값이라 병기 범주 칸의 근거로 보여준다


def vlabel(key: str, v) -> str:
    if v is None:
        return "없음"
    if isinstance(v, list):
        return ", ".join(vlabel(key, x) for x in v) or "없음"
    if isinstance(v, dict):
        return " · ".join(f"{k} {vlabel(key, x)}" for k, x in v.items())
    return VALUE_LABELS.get(f"{key}:{v}", VALUE_LABELS.get(str(v), str(v)))


def control(rule: dict) -> dict:
    """스키마 규칙 → 화면 입력 방식. enum = 선택, number = 숫자 (+ 고정 값), multi = 여러 개 선택, pair = 고위험 두 칸."""
    if "enum" in rule:
        return {"kind": "enum", "options": rule["enum"]}
    pattern = re.fullmatch(r"\^\((.+)\)\$", rule.get("pattern", ""))
    if rule.get("type") == "string" and pattern:
        return {"kind": "enum", "options": pattern.group(1).split("|")}
    if rule.get("type") in ("integer", "number"):
        return {"kind": "number", "consts": []}
    if "oneOf" in rule:
        nums = [r for r in rule["oneOf"] if r.get("type") in ("integer", "number")]
        consts = [r["const"] for r in rule["oneOf"] if "const" in r]
        if nums:
            return {"kind": "number", "consts": consts}
    if rule.get("type") == "object" and set(rule.get("required", [])) == {"hira", "esmo"}:
        return {"kind": "pair", "parts": {k: rule["properties"][k]["enum"] for k in ("hira", "esmo")}}
    if rule.get("type") == "array" and rule.get("items", {}).get("type") == "string":
        return {"kind": "multi"}
    return {"kind": "json"}


def metastatic_site_codes() -> list[str]:
    with open(FIELD_VOCAB, encoding="utf-8-sig", newline="") as f:
        codes = [r["canonical"] for r in csv.DictReader(f) if r["field"] == "metastatic_sites"]
    return list(dict.fromkeys(codes)) + ["other"]


def load_bm():
    spec = importlib.util.spec_from_file_location("bm", ROOT / "src" / "biomarker" / "BM1_ER,PR,HER2,Ki_67,subtype.py")
    bm = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("bm", bm)
    spec.loader.exec_module(bm)
    return bm


# ----------------------------------------------------------------------------------------------------
# 오른쪽 칸: 적용 여부, 필수, A 묶음 (처리해야 처방 가능), 자동 연결 제안
# ----------------------------------------------------------------------------------------------------

def _confirmed(items: dict, key: str):
    it = c.items_get(items, key)
    return it.get("confirmed") if it else None


def rows(items: dict, table=None) -> list[dict]:
    """지금 확정값으로 본 칸 목록. 맞지 않는 칸도 빼지 않고 applies=False와 이유를 단다. table을 주면 그 목록으로 본다."""
    x = {"sub": _confirmed(items, "subtype"), "dis": _confirmed(items, "setting.disease"),
         "phase": _confirmed(items, "setting.phase"), "prior": bool(_confirmed(items, "prior_regimens")),
         "neo": any(r.get("setting") == "neoadjuvant" for r in _confirmed(items, "prior_regimens") or []),
         "er": _confirmed(items, "markers.ER"),
         # 시스템 값으로 본다: 의사가 고친 확정값으로 보면 칸이 잠겨 되돌릴 수 없다
         "rec": (c.items_get(items, "recurrence_type") or {}).get("system")}
    schema_req = set(c.required_items(items))
    # 기준 병기 칸(stage.t 등)이 필수면 값을 주는 c 또는 p 칸을 필수로 보인다
    schema_req |= {c.stage_source(items, k) for k in schema_req | set(STAGE_REQUIRED) if k in c.STAGE_DERIVED}
    out = []
    for key, group, when, why, req in table or ROWS:
        if c.items_get(items, key) is None:
            continue
        applies = when is None or bool(when(x))
        out.append({"key": key, "group": group, "applies": applies, "na": "" if applies else why,
                    "required": applies and (req or key in schema_req)})
    return out


def screen_missing(items: dict) -> list[str]:
    return [r["key"] for r in rows(items) if r["required"] and _confirmed(items, r["key"]) is None]


def attention(items: dict, patient_state: dict) -> dict[str, str]:
    """처음 불러올 때 A 묶음에 올릴 칸과 이유 (필수인데 빈 칸, 판정 불가, 값 충돌). 화면은 이 목록을 끝까지 유지한다."""
    out = {}
    for cf in patient_state.get("conflicts") or []:
        key = CONFLICT_ITEM.get(cf["field"])
        if key:
            vals = " / ".join(str(v.get("raw")) for v in cf.get("candidates") or [])
            out[key] = f"값 충돌: {vals}"
    for r in rows(items):
        if not r["applies"] or r["key"] in out:
            continue
        it = c.items_get(items, r["key"])
        if it.get("system") == "unknown":
            out[r["key"]] = "규칙으로 판정 불가"
        elif r["required"] and it.get("confirmed") is None:
            out[r["key"]] = "기록 없음" if it.get("system") in (None, "not_recorded") else "규칙 값이 확정 형식에 없음"
    return out


def drop_not_applicable(draft: dict) -> dict:
    """해당 없는 선택 칸은 확정 파일에 남기지 않는다 (스키마 필수 칸은 그대로)."""
    items, schema_req = draft["items"], set(c.required_items(draft["items"]))
    for r in rows(items, ROWS + HIDDEN_ROWS):
        if not r["applies"] and r["key"] not in schema_req:
            c.items_get(items, r["key"])["confirmed"] = None
    return draft


PCR_T = ("T0", "Tis")   # pCR의 ypT (ypT0/is ypN0)


def hints(items: dict, subtype_of) -> dict:
    """자동 연결 (설계 §4.4 표): 고른 값과 다르면 화면이 경고만 한다."""
    out = {}
    er, pr, her2 = (_confirmed(items, f"markers.{m}") for m in ("ER", "PR", "HER2"))
    if er and pr and her2:
        sub = subtype_of(er, pr, her2)
        if sub and sub != _confirmed(items, "subtype"):
            out["subtype"] = {"value": sub, "text": f"ER·PR·HER2로 보면 {sub}"}
    group = _confirmed(items, "stage.group")
    if group:
        dis = "metastatic" if group == "IV" else "locally_advanced" if group.startswith("III") else \
            "early" if group.startswith("I") else None
        if dis and dis != _confirmed(items, "setting.disease"):
            out["setting.disease"] = {"value": dis, "text": f"병기군 {group}로 보면 {vlabel('setting.disease', dis)}"}
    # 진단 시 나이를 고치면 기준일 나이도 같은 만큼 (급여 행마다 둘 중 하나를 본다, D #211 검토 2026-12-08)
    dx, at = c.items_get(items, "age_at_diagnosis") or {}, c.items_get(items, "age_at_index") or {}
    if all(isinstance(x.get(k), int) for x in (dx, at) for k in ("system", "confirmed")) and dx["confirmed"] != dx["system"]:
        want = at["system"] + dx["confirmed"] - dx["system"]
        if at["confirmed"] != want:
            out["age_at_index"] = {"value": want, "text": f"진단 시 나이를 {dx['system']} → {dx['confirmed']}로 고쳤으면 기준일 나이는 {want}"}
    # pCR = ypT0/is·ypN0. 선행 뒤 병기와 pCR이 어긋나면 알린다 (급여 T-DM1·capecitabine 보조 행이 pCR을 봄, D #211)
    ypt, ypn, pcr = (_confirmed(items, k) for k in ("stage.ypt", "stage.ypn", "pcr"))
    if ypt in PCR_T and ypn == "negative" and pcr == "no":
        out["pcr"] = {"value": "yes", "text": f"yp{ypt}·ypN0이면 pCR"}
    elif pcr == "yes" and ((ypt and ypt not in PCR_T + ("not_assessed", "not_applicable")) or ypn == "positive"):
        bad = " · ".join(x for x in (f"yp{ypt}" if ypt and ypt not in PCR_T + ("not_assessed", "not_applicable") else "", "ypN 양성" if ypn == "positive" else "") if x)
        out["pcr"] = {"value": "no", "text": f"{bad}이면 pCR 아님"}
    return out


# ----------------------------------------------------------------------------------------------------
# 왼쪽 검사 결과 (원문), 칸별 AI 근거, 경고 띠
# ----------------------------------------------------------------------------------------------------

def _cells(node: dict, prefix: str = ""):
    for k, v in node.items():
        path = f"{prefix}{k}"
        if not isinstance(v, dict):
            continue
        if "status" in v and "source" in v:
            yield path, v
            for h in v.get("history") or []:
                yield path, h
        else:
            yield from _cells(v, path + ".")


def _list_cells(fields: dict):
    """칸이 아닌 목록(영상 소견, 투약)도 원문 위치가 있으면 왼쪽에 보인다. (경로, 칸 모양 dict)."""
    for f in fields.get("imaging_findings") or []:
        sites = vlabel("", f.get("sites") or [])
        yield f"imaging:{f.get('modality')}", {**f, "raw": (f.get("source") or {}).get("quote"),
                                                "observed_date": f.get("date"),
                                                "note": f"{sites} · {CERTAINTY.get(f.get('certainty'), f.get('certainty'))}"}
    stage = fields.get("stage") or {}
    operated = any((stage.get(k) or {}).get("status") == "present" for k in ("ptnm", "yptnm"))
    for t in fields.get("treatment_history") or []:
        # 수술 병리가 없어 입력 모듈이 선행으로 본 투약 (투약 줄에 '선행' 표시 없음): 확인 사유를 붙인다
        quote = (t.get("source") or {}).get("quote") or ""
        guessed = t.get("setting") == "neoadjuvant" and not operated and "선행" not in quote
        note = NO_SURGERY_NEO if guessed else None
        yield f"treatment:{t.get('setting')}", {**t, "raw": (t.get("source") or {}).get("quote"),
                                                 "observed_date": t.get("start_date"), "note": note}


def _raw_text(path: str, cell: dict) -> str:
    """원문 표기. 유전자 칸은 인용이 "검출되지 않음" 아래의 유전자 이름 나열뿐이라, 미검출이면 판정만 쓰고
    검출이면 판정 뒤에 변이 원문을 붙인다."""
    raw = cell.get("raw") or (cell.get("source") or {}).get("quote") or ""
    if path in ("receptors.er_percent", "receptors.pr_percent"):   # "Allred score 0" → "Score 0" (2026-12-07 A 요청)
        raw = ALLRED_RE.sub("Score", raw)
    if path in SEX_AGE:   # "F/43" 한 구절에서 성별·나이를 따로 (2026-12-07 A 요청)
        m = SEX_AGE_RE.search(raw)
        if m:
            return m.group(SEX_AGE[path])
    if path in DAY_PATHS:   # 날짜만. 뒤의 부위 설명은 전이 부위 칸에 따로 있다 (2026-12-07 A 요청)
        m = DATE_RE.search(raw)
        return m.group(0) if m else "de novo" if "de novo" in raw.lower() else raw
    if path.startswith("molecular.") and cell.get("result"):
        result = GENE_RESULT.get(cell["result"], cell["result"])
        return result if cell["result"] == "not_detected" else f"{result} · {raw}"
    return raw


def _label(path: str) -> str:
    kind, _, sub = path.partition(":")
    if kind == "imaging":
        return f"영상 {IMAGING.get(sub, sub)}"
    if kind == "treatment":
        return TREATMENT.get(sub, "투약")
    gene = path.split(".")[-1]
    if path.startswith("molecular.") and gene in ("BRCA1", "BRCA2"):
        return "g" + gene   # 검사 종류와 관계없이 gBRCA로 본다 (A 결정 2026-10-21, BM1 _gene_marker)
    return PS_LABELS.get(path, gene)


def documents(chart: str, patient_state: dict) -> list[dict]:
    """문서마다 원문과, 그 문서에서 읽은 칸 (원문 표기 그대로)."""
    docs = [{"doc_id": d.doc_id, "doc_type": d.doc_type, "type_label": DOC_TYPES.get(d.doc_type, d.doc_type),
             "doc_date": d.doc_date, "start": d.start, "text": d.text, "values": []} for d in split(chart)]
    by_id = {d["doc_id"]: d for d in docs}
    seen = set()
    fields = patient_state.get("fields") or {}
    conflicted = [(cf["field"], cand) for cf in patient_state.get("conflicts") or [] for cand in cf.get("candidates") or []]
    for path, cell in [*_cells(fields), *_list_cells(fields), *conflicted]:
        src = cell.get("source") or {}
        if path in SKIP_PS or src.get("doc_id") not in by_id or src.get("char_start") is None:
            continue
        if (path, src["char_start"]) in seen:
            continue
        seen.add((path, src["char_start"]))
        by_id[src["doc_id"]]["values"].append({
            "label": _label(path), "raw": _raw_text(path, cell), "note": cell.get("note") if path.startswith(("imaging:", "treatment:")) else None,
            "status": cell.get("status"), "specimen": cell.get("specimen"), "observed_date": cell.get("observed_date"),
            "start": src["char_start"], "end": src["char_end"]})
    for d in docs:
        # 분자병리는 gBRCA1·gBRCA2를 다른 유전자보다 위에 (2026-12-07 A 요청)
        d["values"].sort(key=lambda v: (not v["label"].startswith("gBRCA"), v["start"]))
    # 날짜순 (같은 날은 차트 순서, 날짜 없는 문서는 끝에. 2026-12-07 A 요청)
    return sorted(docs, key=lambda d: (d["doc_date"] is None, d["doc_date"] or ""))


def _day_date(patient_state: dict, day):
    dx = ((patient_state.get("fields") or {}).get("diagnosis") or {}).get("diagnosis_date") or {}
    if day is None or dx.get("status") != "present" or not isinstance(dx.get("value"), str) or len(dx["value"]) != 10:
        return None
    return (date.fromisoformat(dx["value"]) + timedelta(days=day)).isoformat()


def _raw(cell) -> str | None:
    return cell.get("raw") if isinstance(cell, dict) and cell.get("status") == "present" else None


def _recurrence_sites(fields: dict, rec_type: str) -> str:
    """재발·전이된 부위 원문. 원격 전이는 부위가 적힌 영상 소견 중 가장 이른 날의 것(확정 먼저, 없으면 의심. 뒤의 진행
    판독은 빼서 처음 전이를 보인다), 없으면 재발 기록의 전이 부위 원문. 국소 재발은 재발 기록 원문 (흉벽 국소 재발).
    가운뎃점은 쉼표로 (폐·간 → 폐, 간)."""
    rec = fields.get("recurrence") or {}
    if rec_type != "distant":
        return (_raw(rec.get("status")) or "").replace("·", ", ")
    found = [f for f in fields.get("imaging_findings") or [] if f.get("sites") and (f.get("source") or {}).get("quote")]
    sure = [f for f in found if f.get("certainty") == "confirmed"] or found
    dated = [date.fromisoformat(f["date"]) for f in sure if len(f.get("date") or "") == 10]
    first = min(dated) if dated else None

    def at_first(f):   # 처음 전이를 찾은 검사들 (첫 검사 뒤 30일 안. CT 뒤 며칠 만의 뼈 스캔도 같은 진단)
        d = f.get("date") or ""
        return first is None or len(d) != 10 or (date.fromisoformat(d) - first).days <= 30

    def tag(f):
        q = f["source"]["quote"]
        return "" if f.get("certainty") == "confirmed" or re.search(r"의심|의증|r/o", q) else f" ({CERTAINTY.get(f.get('certainty'), '')})"
    text = " / ".join(f["source"]["quote"] + tag(f) for f in sure if at_first(f))
    return (text or _raw(rec.get("metastatic_sites")) or "").replace("·", ", ")


def reasons(patient_state: dict, br: dict, draft: dict) -> dict[str, str]:
    """칸마다 AI 값의 근거 한 줄 (B 판정 이유·규칙 ID, A 계산식, 원문 표기). 칸 아래 "AI:" 옆에 붙인다."""
    recs = {r["marker"]: r for r in br.get("records") or []}
    items, fields = draft["items"], patient_state.get("fields") or {}
    stage, patient = fields.get("stage") or {}, fields.get("patient") or {}
    setting = br.get("setting") or {}
    out = {}
    for m in ("ER", "PR", "HER2", "Ki-67", "PD-L1"):
        r = recs.get(m)
        if r:
            out[f"markers.{m}"] = r.get("reason", "")
    ev = (recs.get("Ki-67") or {}).get("evidence") or {}
    rg = ev.get("range")
    ki = (f"{ev['percent']:g}%" if ev.get("percent") is not None else
          f"{rg[0]:g}-{rg[1]:g}%" if isinstance(rg, (list, tuple)) and len(rg) == 2 else "미측정")
    out["molecular_subtype"] = f"Ki-67 {ki} (> 20% luminal B)"
    gb = (items.get("markers") or {}).get("gBRCA")
    if gb:   # 합친 값 옆에 유전자별 값 (BRCA1 음성 · BRCA2 양성). 확정 칸은 하나 그대로 (2026-12-07)
        out["markers.gBRCA"] = " · ".join(f"{g[1:]} {vlabel('markers.gBRCA', v)}" for g, v in (gb.get("detail") or {}).items())
    st = {m: (recs.get(m) or {}).get("status") for m in ("ER", "PR", "HER2")}
    out["subtype"] = f"ER {vlabel('', st['ER'])} · PR {vlabel('', st['PR'])} · HER2 {vlabel('', st['HER2'])}"
    ext = stage.get("disease_extent") or {}
    # 병기 범주는 B 판정 이유의 첫 마디(진단 시 … 재발)만. 차수 이유는 차수 칸에 있다. 전이성은 전이 부위를, 그 밖은
    # 병기 원문을 붙인다 (2026-12-07 A 요청)
    first = setting.get("reason", "").split(" / ")[0]
    sites_now = _confirmed(items, "metastatic_sites")
    if setting.get("disease") == MET:
        out["setting.disease"] = first + (f" / 전이 부위: {vlabel('metastatic_sites', sites_now)}" if sites_now else "")
    else:
        out["setting.disease"] = first + (f" · 병기 원문 {ext['raw']}" if _raw(ext) else "")
    phase = c.items_get(items, "setting.phase") or {}
    out["setting.phase"] = f"규칙: {phase.get('note') or ''}. 수술 시점은 시스템이 고를 근거가 없어 수술 기록 유무로 정함"
    basis_t = c.stage_source(items, "stage.t")
    for key, kind, name in (("c", "ctnm", "임상 병기"), ("p", "ptnm", "병리 병기"), ("yp", "yptnm", "선행 뒤 병리 병기")):
        tnm = stage.get(kind)
        if _raw(tnm):
            base = " · 치료 결정 기준 (C 검색·고위험 판정)" if basis_t == f"stage.{key}t" else ""
            out[f"stage.{key}t"] = f"{name} 원문 {tnm['raw']}{base}"
            n = ((tnm.get("value") or {}).get("n")) or ""
            out[f"stage.{key}n"] = f"{name} {n} → N0 음성 / N1mi 이상 양성 / NX 평가 안됨"
    if _raw(stage.get("group")):
        out["stage.group"] = f"원문 {stage['group']['raw']}"
    if _raw(stage.get("positive_ln_count")):
        out["stage.positive_ln_count"] = f"원문 {stage['positive_ln_count']['raw']} (양성 / 검사)"
    if _raw((fields.get("diagnosis") or {}).get("grade")):
        out["grade"] = f"원문 {fields['diagnosis']['grade']['raw']}"
    meno = patient.get("menopausal_status")
    if _raw(meno):
        b = _raw(patient.get("menopausal_basis"))
        out["menopausal_status"] = f"원문 {meno['raw']}" + (f" · 근거 {b}" if b else "") + \
            (" · 이행기는 폐경 전으로 봄" if (meno.get("value") == "perimenopausal") else "")
    hr = c.items_get(items, "high_risk_early")
    if hr:
        out["high_risk_early"] = (f"재발 고위험군이면 보조 내분비요법에 abemaciclib(CDK4/6 억제제)를 더한다. 급여(공고 9장 2 주2): 양성 림프절 4개↑, "
                                  f"또는 1~3개 + (T3↑ 또는 3등급) · ESMO(E08): 급여 조건 또는 1~3개 + Ki-67 20%↑. {hr.get('note') or ''}")
    sites = c.items_get(items, "metastatic_sites")
    if sites and sites.get("system") is not None:
        out["metastatic_sites"] = "재발·병기 기록의 전이 부위"
    rec_type = c.items_get(items, "recurrence_type") or {}
    if rec_type.get("system") not in (None, "none", "unknown"):
        where = _recurrence_sites(fields, rec_type["system"])
        if where:   # 재발 유형 옆에 전이된 부위 원문 (2026-12-07 A 요청, VC-0112 "폐, 간 다발성 전이")
            out["recurrence_type"] = where
    if setting.get("disease") == MET:
        why = setting.get("reason", "").split(" / ")
        out["setting.line_endocrine"] = next((w for w in why if "내분비" in w), "")
        out["setting.line_chemo"] = next((w for w in why if "항암" in w), "")
        # 심평원 차수 간주는 확인 칸 대신 차수 칸의 근거로 보인다 (2026-12-07 A 결정). 값은 규칙 판정 그대로 저장된다
        for cat, key in (("endocrine", "setting.line_endocrine"), ("chemo", "setting.line_chemo")):
            deem = [f"{d['basis']} ({DEEM_STATUS[d['status']]})" for d in fields.get("deemed_lines") or []
                    if d.get("category") == cat and d.get("status") in DEEM_STATUS and d.get("basis")]
            if deem:   # 근거는 번호를 단 줄로 (2026-12-07 A 요청)
                lines = "\n".join(f"{n}. {x}" for n, x in enumerate(deem, 1))
                out[key] = "\n".join(x for x in (out[key], f"근거: {lines}") if x)
    anthra = [_dose_line(d) for d in (fields.get("anthracycline_drug_dose") or {}).get("drugs") or []]
    if any(anthra):   # 누적 용량 대신 1회 용량 · 주기 · 횟수 (2026-12-07 A 요청)
        out["anthracycline_cumulative"] = "\n".join(a for a in anthra if a)
    # 빈 설명은 빼서 화면이 note로 채우게 둔다. gBRCA는 유전자별 값이 없으면 비운 채로 둔다 (note의 영어 코드 대신 값만)
    return {k: no_keys(v) for k, v in out.items() if v or k == "markers.gBRCA"}


INTERVAL = {7: "q1w", 14: "q2w", 21: "q3w", 28: "q4w"}


def _dose_line(d: dict) -> str | None:
    """doxorubicin 60 mg/m2 * q3w × 4회. 1회 용량을 모르면 None."""
    dose, cyc = d.get("dose_per_admin") or {}, d.get("cycles") or {}
    if dose.get("value") is None:
        return None
    every = INTERVAL.get(cyc.get("interval_days"), f"{cyc['interval_days']}일마다" if cyc.get("interval_days") else None)
    return (f"{d.get('drug')} {dose['value']:g} {dose.get('unit') or ''}".rstrip() + (f" * {every}" if every else "")
            + (f" × {cyc['value']}회" if cyc.get("value") is not None else ""))


DEEM_STATUS = {"met": "충족", "not_met": "불충족"}
RULE_KEY = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+"                  # 규칙 ID (BM2-ER-ALLRED-TOTAL, DEEM-SG-1Y)


def no_keys(text: str) -> str:
    """AI 설명에서 규칙 ID·내부 문서 위치를 뺀다 (화면에는 판정 이유만)."""
    text = re.sub(rf"\s*\((?:{RULE_KEY}|E\d\d)(?:,\s*{RULE_KEY})*\)", "", text)     # (BM2-…), ESMO(E08)
    text = re.sub(rf":\s*{RULE_KEY}(?:,\s*{RULE_KEY})*", "", text)                  # 규칙 충족: DEEM-…, DEEM-…
    return re.sub(r",?\s*전달 문서 [\w.]+절", "", text)


REGIMEN_SETTING = {"neoadjuvant": "선행요법", "adjuvant": "보조요법", "palliative": "고식요법"}


def _regimen_line(r: dict, dx_date: str | None) -> str:
    """날짜 약+약 (단계, 내분비 N차, 항암 N차, 반응). 날짜는 진단일 + start_day (모르면 '날짜 모름')."""
    day = r.get("start_day")
    when = ((date.fromisoformat(dx_date) + timedelta(days=day)).isoformat()
            if dx_date and day is not None else "날짜 모름")
    tags = [REGIMEN_SETTING.get(r.get("setting"), vlabel("", r.get("setting")))]
    tags += [f"내분비 {r['line_endocrine']}차"] if r.get("line_endocrine") else []
    tags += [f"항암 {r['line_chemo']}차"] if r.get("line_chemo") else []
    tags += [str(r["response"])] if r.get("response") not in (None, "unknown") else []
    return f"{when} {'+'.join(r['drugs'])} ({', '.join(tags)})"


def summary(key: str, v, dx_date: str | None = None) -> str | None:
    """선택창 없이 보여 주는 칸(이전 요법, 차수 간주, 누적 용량)의 요약. 이전 요법은 시작일 순서로 한 줄씩 (2026-12-07 A 요청)."""
    if v is None:
        return None
    if key == "prior_regimens":
        rs = sorted(v, key=lambda r: (r.get("start_day") is None, r.get("start_day") or 0))
        return "\n".join(_regimen_line(r, dx_date) for r in rs) or "없음"
    if key == "deemed_lines":
        return ", ".join(f"{k} {vlabel('', s)}" for k, s in v.items()) or "없음"
    if key == "anthracycline_cumulative":
        return ", ".join(f"{d} {x['value']} mg/m2" if isinstance(x, dict) else f"{d} {vlabel('', x)}"
                         for d, x in v.items()) or "받지 않음"
    return None


def warnings(patient_state: dict, br: dict) -> list[dict]:
    """경고 띠 (설계 §9.2): 값 충돌만. 시행하지 않은 검사는 칸에 미시행으로 보이고, B 검사 공백 규칙(BM-4)의 권고는
    추천 약과 상관없이 떠서 보이지 않는다 (약에 필요한 검사 권고는 화면 2에 나온다)."""
    out = []
    for cf in patient_state.get("conflicts") or []:
        vals = ", ".join(str(x.get("raw")) for x in cf.get("candidates") or [])
        out.append({"kind": "값 충돌", "text": f"{PS_LABELS.get(cf['field'], cf['field'])}: {vals}. 확인 필요"})
    return out


class App:
    def __init__(self, cases_dir: Path | list[Path] | object, save_dir: Path | object, app_dir: Path | None = None,
                 model: str = s2.DEFAULT_MODEL, llm_host: str | None = None):
        """cases_dir: 사례 폴더 하나·여럿 (FolderSource) 또는 차트 받는 곳 (sources.HospitalDbSource 등).
        save_dir: 확정 파일 폴더 (records.FileStore) 또는 확정값 저장소 (records.DbStore 등)."""
        self.source = (FolderSource([cases_dir]) if isinstance(cases_dir, Path) else
                       FolderSource(cases_dir) if isinstance(cases_dir, (list, tuple)) else cases_dir)
        self.store = FileStore(save_dir) if isinstance(save_dir, Path) else save_dir
        self.decision_dir = (app_dir / "decisions") if app_dir else s2.DECISION_DIR
        self.recommender = s2.Recommender(None, model, (app_dir / "recommendations") if app_dir else s2.REC_DIR, llm_host)
        self.extractor = Extractor((app_dir or s2.DECISION_DIR.parent) / "extracted", llm_host)
        self._bm = None
        self._drugs = None
        self.controls = {k: control(r) for k, r in c.item_rules().items()}
        self.controls["metastatic_sites"]["options"] = metastatic_site_codes()

    @property
    def bm(self):
        self._bm = self._bm or load_bm()
        self.recommender.bm = self._bm
        return self._bm

    def patient_state(self, case: str, input: str = "answer") -> dict:
        """input: answer (정답 patient_state) / llm (입력 모듈이 차트에서 만든 것)."""
        if case not in self.cases():
            raise KeyError(f"없는 사례: {case}")
        if input == "llm":
            return self.extractor.result(case)
        if input != "answer":
            raise ValueError(f"입력 방식은 answer 또는 llm: {input}")
        ps = self.source.answer(case, "patient_state")
        if ps is None:
            raise KeyError(f"{case}: 정답 patient_state 없음")
        return ps

    # ---------- 화면 2 ----------
    def screen2(self, case: str, version: int) -> dict:
        """확정 파일 + 추천 진행 상태 + 기타 처방 약 목록. 확정 파일은 사례(patient_ref) 이름으로 저장된다."""
        if case not in self.cases():
            raise KeyError(f"없는 사례: {case}")
        doc = self.store.load(case, version)
        self._drugs = self._drugs or s2.drug_list()
        _ = self.bm
        return {"confirmed": doc, "rec": self.recommender.status(case, version), "drugs": self._drugs,
                "drug_types": s2.drug_types(self._drugs),
                "lhrh": s2.lhrh_drugs(), "input": self.store.input_of(case, version),
                "decisions": sorted(p.name for p in (self.decision_dir / case).glob("v*.json")),
                "versions": self.saved(case)}

    def saved(self, case: str) -> list[str]:
        """저장된 확정 버전 이름 (화면 표시용 v<n>.json)."""
        return [f"v{n}.json" for n in self.store.versions(case)]

    def finalize(self, draft: dict, by: str, input: str | None = None) -> tuple[str | None, dict, list[str]]:
        return self.store.finalize(draft, by, input)

    def rec_start(self, case: str, version: int, force: bool = False, input: str = "answer") -> dict:
        """확정할 때 남긴 입력값이 있으면 그것을 쓴다 (정답으로 확정한 버전에 LLM 값을 섞지 않게)."""
        doc = self.store.load(case, version)
        ps = self.patient_state(case, self.store.input_of(case, version) or input)
        _ = self.bm
        return self.recommender.start(ps["patient_ref"], version, doc, ps, force)

    def cases(self) -> list[str]:
        return self.source.cases()

    def find(self, query: str) -> list[dict]:
        return self.source.find(query)

    def extract_start(self, case: str, force: bool = False) -> dict:
        if case not in self.cases():
            raise KeyError(f"없는 사례: {case}")
        return self.extractor.start(case, self.source.chart(case), force)

    def draft(self, case: str, input: str = "answer") -> dict:
        ps = self.patient_state(case, input)
        br = self.source.answer(case, "biomarker_record") if input == "answer" else None
        br = br or self.bm.assess(ps)
        chart = self.source.chart(case)
        draft = c.build_draft(ps, br)
        index_day = ps.get("index_day")
        dx_date = _day_date(ps, 0)
        return {**self.state(draft, dx_date),
                "saved": self.saved(ps["patient_ref"]),
                "header": {"index_day": index_day, "index_date": _day_date(ps, index_day), "dx_date": dx_date, "input": input,
                           "source": self.source.kind, "store": self.store.kind},
                "attention": attention(draft["items"], ps),
                "documents": documents(chart, ps), "reasons": reasons(ps, br, draft), "warnings": warnings(ps, br)}
    def state(self, draft: dict, dx_date: str | None = None) -> dict:
        """초안이 바뀔 때마다 화면이 다시 받는 것: 초안, 칸 목록, 자동 연결 제안, 빈 필수 칸, 요약 표시.
        dx_date(진단일)는 이전 요법 날짜 계산에 쓴다 (화면이 header.dx_date를 다시 보낸다)."""
        items = draft["items"]
        shown = {k: summary(k, _confirmed(items, k), dx_date) for k in ("prior_regimens", "deemed_lines", "anthracycline_cumulative")}
        return {"draft": draft, "rows": rows(items), "hints": hints(items, self.bm.subtype_of),
                "missing": screen_missing(items), "summary": {k: v for k, v in shown.items() if v is not None}}

    def meta(self) -> dict:
        return {"labels": LABELS, "value_labels": VALUE_LABELS, "controls": self.controls, "cases": self.cases()}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):   # 요청 기록에 환자 ID가 남지 않게 끈다
            pass

        def do_GET(self):
            url = urlparse(self.path)
            try:
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if url.path == "/":
                    self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
                elif url.path == "/screen2":
                    self._send(200, HTML2.read_bytes(), "text/html; charset=utf-8")
                elif url.path == "/api/screen2":
                    self._send(200, app.screen2(q.get("case", ""), int(q.get("version", 0))))
                elif url.path == "/api/rec/status":
                    self._send(200, app.recommender.status(q.get("case", ""), int(q.get("version", 0))))
                elif url.path == "/api/extract/status":
                    self._send(200, app.extractor.status(q.get("case", "")))
                elif url.path == "/api/meta":
                    self._send(200, app.meta())
                elif url.path == "/api/draft":
                    self._send(200, app.draft(q.get("case", ""), q.get("input", "answer")))
                else:
                    self._send(404, {"error": "없는 주소"})
            except (KeyError, ValueError) as e:
                self._send(404, {"error": str(e)})

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path == "/api/find":           # 이름이 주소·요청 기록에 남지 않게 POST로 받는다
                    self._send(200, {"hits": app.find(body.get("q", ""))})
                elif self.path == "/api/set":
                    self._send(200, app.state(c.set_item(body["draft"], body["key"], body.get("value"), body.get("reason")),
                                                  body.get("dx_date")))
                elif self.path == "/api/finalize":
                    by = (body.get("confirmed_by") or "").strip()
                    draft = body["draft"]
                    errors = [] if by else ["확정자 ID를 입력하세요 (가명 ID)"]
                    errors += [f"{k}: 필수 칸이 비어 있음" for k in screen_missing(draft["items"])]
                    if errors:
                        self._send(200, {"errors": errors})
                        return
                    memo = (body.get("memo") or "").strip()
                    if memo:
                        draft["memo"] = memo
                    path, doc, errors = app.finalize(drop_not_applicable(draft), by, body.get("input"))
                    self._send(200, {"errors": errors, "doc": doc, "path": path})
                elif self.path == "/api/extract/start":
                    self._send(200, app.extract_start(body["case"], bool(body.get("force"))))
                elif self.path == "/api/rec/start":
                    self._send(200, app.rec_start(body["case"], int(body["version"]), bool(body.get("force")),
                                                  body.get("input") or "answer"))
                elif self.path == "/api/decision":
                    doc = app.store.load(body["case"], int(body["version"]))
                    rec = app.recommender.status(body["case"], int(body["version"]))
                    path, out, errors = s2.save_decision(body, doc, rec, app.decision_dir)
                    self._send(200, {"errors": errors, "doc": out, "path": str(path) if path else None})
                else:
                    self._send(404, {"error": "없는 주소"})
            except (KeyError, ValueError, TypeError) as e:
                self._send(400, {"error": f"{type(e).__name__}: {e}"})

    return Handler


def main():
    ap = argparse.ArgumentParser(description="화면 1 처방 조건 확인 + 화면 2 처방 추천·선택 로컬 서버")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--host", default="127.0.0.1",
                    help="여는 주소. 기본 127.0.0.1(이 PC만). 0.0.0.0이면 같은 망의 다른 PC에서도 열린다 (로그인 없음, 인터넷에 열지 말 것)")
    ap.add_argument("--cases", type=Path, nargs="+", default=[DEFAULT_CASES],
                    help="사례 폴더 (여럿 가능, 예: data/virtual_hospital/tcga/charts data/virtual_hospital/tcga_recur/charts)")
    ap.add_argument("--db", type=Path, nargs="?", const=True, default=None,
                    help="사례 폴더 대신 가상 병원 DB에 차트를 요청한다 (경로를 안 주면 data/virtual_hospital/local/virtual_hospital.db)")
    ap.add_argument("--save-dir", type=Path, default=c.SAVE_DIR, help="확정 파일 (confirmed_state) 폴더 (--records가 없을 때)")
    ap.add_argument("--records", type=Path, nargs="?", const=True, default=None,
                    help="확정값을 파일 대신 병원 기록 DB에 저장한다. --db를 쓰면 기본으로 켜지고, 경로를 안 주면 "
                         "가상 병원 DB 옆의 hospital_records.db (db build로 지워지지 않는 별도 파일)")
    ap.add_argument("--app-dir", type=Path, default=None, help="추천·처방 결정 폴더 (기본 data/app)")
    ap.add_argument("--model", default=s2.DEFAULT_MODEL, help="추천 LLM (llm/config.toml에 [recommend]가 없을 때)")
    ap.add_argument("--llm-host", default=None, help="추천·입력 모듈 LLM 주소. GPU 서버는 SSH 터널을 연 뒤 http://127.0.0.1:11435")
    args = ap.parse_args()
    source = (HospitalDbSource(None if args.db is True else args.db.resolve()) if args.db
              else [p.resolve() for p in args.cases])
    if isinstance(args.records, Path):
        store = DbStore(args.records.resolve())
    elif args.records or args.db:                  # 기본 위치: 가상 병원 DB 옆
        store = DbStore((source.path if args.db else c.ROOT / "data" / "virtual_hospital" / "local" / "x").with_name(RECORDS_DB))
    else:
        store = args.save_dir.resolve()
    app = App(source, store, args.app_dir.resolve() if args.app_dir else None, args.model, args.llm_host)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    where = app.store.path if app.store.kind == "records_db" else app.store.save_dir
    print(f"화면 1: http://127.0.0.1:{args.port}  ({app.source.kind}, 사례 {len(app.cases())}개, 확정 저장 {where})")
    if args.host not in ("127.0.0.1", "localhost"):
        print("같은 망의 다른 PC에서: " + ", ".join(f"http://{ip}:{args.port}" for ip in lan_addresses(args.host)))
        print("주의: 로그인이 없어 같은 망의 누구나 열 수 있습니다. 팀만 있는 망에서 쓰는 동안만 여세요.")
    server.serve_forever()


def lan_addresses(host: str) -> list[str]:
    """다른 PC가 접속할 이 PC 주소. 0.0.0.0이면 이 PC의 IPv4 주소들 (밖으로 요청을 보내지 않고 이름으로만 찾는다)."""
    if host not in ("0.0.0.0", ""):
        return [host]
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        ips = []
    return [ip for ip in ips if not ip.startswith("127.")] or ["<이 PC의 IP>"]


if __name__ == "__main__":
    main()

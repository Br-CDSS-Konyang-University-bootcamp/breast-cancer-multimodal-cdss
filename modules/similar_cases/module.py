"""모듈 4-B · 병리적 유사 환자 조회, 파트 2 수술 후 치료 참고 (담당 D).

아형 · 종양 크기(pT) · 림프절(pN)이 같은 TCGA-BRCA 과거 환자 중 종양 사진(H&E)과 나이가 가장 비슷한 10명과
그들이 받은 치료 · 경과를 보여 준다. 검색 코드는 retrieval/ (자세한 것은 README.md).

- 입력: 환자에게 처방 모듈의 확정 파일(`<차트>/expected/confirmed_state.json`)이 있으면 그 값(아형, pT, pN, 나이, 폐경,
  병기 상황)을 쓰고, 없으면 환자 정보 칸(subtype, age, 있으면 pt · pn)만 쓴다. pT · pN을 모르면 아형만으로 거른다.
  확정 파일은 형식(items.*.confirmed)만 읽고 처방 모듈 코드는 불러오지 않는다.
- 사진: 환자 칸 `slide_h5`(팀 모듈 1 형식 .h5 경로)가 있으면 사진까지 비교하고, 없으면 임상 조건과 나이로 순위를 매긴다.
  4-B 종양 타일 규칙을 통과하는 타일이 없으면 조직 전체 타일로 대신하고 결과에 주의 문구를 붙인다
  (다른 병원 슬라이드에서 흔함: BCNB 외부 검증에서 44%).
- 필요한 것: db/hoptimus_v7/ 검색 DB (레포에 있음), 파이썬 패키지 numpy · pandas (h5 검색은 h5py).
- 끄는 환자: 선행항암 환자, 생검 단계(BCNB) 환자. 둘 다 검색 기준(수술 전 치료 없이 절제한 조직의 pT · pN)과 맞지 않는다.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_DIR = HERE / "db" / "hoptimus_v7"
DB_FILES = ("patients.csv", "embeddings.npz", "debias_proj.npz")
CHART_DIRS = (  # 처방 모듈(mini)의 차트 폴더. 확정 파일만 읽는다
    HERE.parent / "prescription" / "data" / "virtual_hospital" / "tcga" / "charts",
    HERE.parent / "prescription" / "data" / "virtual_hospital" / "tcga_recur" / "charts",
    HERE.parent / "prescription" / "data" / "virtual_hospital" / "local" / "bcnb" / "charts",
    HERE.parent / "prescription" / "tests" / "fixtures" / "virtual_charts",
)
K = 10
BIOPSY_REASON = "수술 후 환자만 (생검 단계 · 비활성)"

MODULE = {"id": "similar_cases", "title": "병리적 유사 환자 조회", "kind": "predict", "stage": None, "owner": "D"}

_db = None


def is_biopsy_stage(patient: dict) -> bool:
    """수술 전 생검 단계(BCNB) 환자인지: 출처가 BCNB이거나 ID가 VH-B… · BCNB-… 꼴. pT · pN이 아직 없다"""
    pid = str(patient.get("id", "")).upper()
    return patient.get("source") == "BCNB" or pid.startswith(("VH-B", "BCNB-"))


def check(patient: dict) -> str | None:
    # 검색 기준이 치료 전 절제 조직이라 선행항암 환자는 쓰지 않는다 (계획서 2-6)
    if patient.get("neoadjuvant"):
        return "선행항암 · 비활성"
    if is_biopsy_stage(patient):
        return BIOPSY_REASON
    if not all((DB_DIR / f).is_file() for f in DB_FILES):
        return "검색 DB 없음 · README 참고"
    if not all(importlib.util.find_spec(m) for m in ("numpy", "pandas")):
        return "numpy · pandas 없음"
    if not _subtype(patient.get("subtype")) and confirmed_file(patient) is None:
        return "아형 없음 · 비활성"
    return None


def run(patient: dict, results: dict) -> dict:
    api = _api()
    global _db
    if _db is None:
        _db = api.load(DB_DIR)
    query, source = make_query(patient, api)
    vec = None
    if patient.get("slide_h5"):
        info = api.embed_h5_info(patient["slide_h5"])  # 종양 타일이 없으면 조직 전체 타일 (주의 문구가 붙음)
        query["slide_tiles"] = info["tiles"]
        vec = api.query_vector(_db, info["vector"])
    res = api.find_similar(_db, query, vec, K)
    s = res["summary"]
    q = res["query"]
    basis = "사진 + 나이" if vec is not None else "임상 조건 + 나이 (사진 없음)"
    summary = (f"{q['subtype']} 과거 환자 {q['candidates']}명 중 {s['neighbors']}명 · 비교 기준 {basis} · "
               f"재발 {s.get('recurrence', 0)}명")
    res["input"] = {"source": source, "basis": basis}
    return {"summary": summary, "data": res}


def make_query(patient: dict, api) -> tuple[dict, str]:
    """확정 파일이 있으면 그 값으로, 없으면 환자 정보 칸으로 검색 조건을 만든다."""
    path = confirmed_file(patient)
    if path is not None:
        query = api.query_from_confirmed(json.loads(path.read_text(encoding="utf-8")))
        query["patient_ref"] = patient["id"]
        if query.get("subtype"):
            return query, f"확정 파일 {path.parent.parent.name}"
    age = patient.get("age")
    disease = "metastatic" if str(patient.get("stage", "")).startswith("전이") else None
    query = {"patient_ref": patient["id"], "subtype": _subtype(patient.get("subtype")),
             "pt_group": api.t_group(patient.get("pt")), "pn_group": _pn(patient.get("pn")),
             "age": age if isinstance(age, (int, float)) else None, "meno_group": None, "node": None,
             "disease": disease, "phase": None}
    return query, "환자 정보 칸"


def confirmed_file(patient: dict) -> Path | None:
    ref = patient.get("chart_ref") or patient.get("id")
    for base in CHART_DIRS:
        p = base / str(ref) / "expected" / "confirmed_state.json"
        if p.is_file():
            return p
    return None


def _subtype(text) -> str | None:
    """화면 표기(HR+/HER2−, 유니코드 빼기)를 DB 표기(HR+/HER2-, TNBC)로."""
    s = str(text or "").replace("−", "-").replace("–", "-").replace(" ", "")
    s = "TNBC" if s in {"HR-/HER2-", "삼중음성"} else s
    return s if s in {"HR+/HER2-", "HR+/HER2+", "HR-/HER2+", "TNBC"} else None


def _pn(text) -> str | None:
    s = str(text or "").upper().removeprefix("P").removeprefix("C")
    return "N0" if s.startswith("N0") else "N1" if s.startswith("N1") else "N2+" if s.startswith(("N2", "N3")) else None


def _api():
    if str(HERE) not in sys.path:
        sys.path.append(str(HERE))  # 이 폴더의 retrieval 패키지
    from retrieval import api
    return api

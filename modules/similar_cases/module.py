"""모듈 4-B · 병리적 유사 환자 조회, 파트 2 수술 후 치료 참고 (담당 D).

아형 · 종양 크기(pT) · 림프절(pN)이 같은 TCGA-BRCA 과거 환자 중 종양 사진(H&E)과 나이가 가장 비슷한 10명과
그들이 받은 치료 · 경과를 보여 준다. 검색 코드는 retrieval/ (자세한 것은 README.md).

- 입력: 환자에게 처방 모듈의 확정 파일(`<차트>/expected/confirmed_state.json`)이 있으면 그 값(아형, pT, pN, 나이, 폐경,
  병기 상황)을 쓰고, 없으면 환자 정보 칸(subtype, age, 있으면 pt · pn)만 쓴다. pT · pN을 모르면 아형만으로 거른다.
  확정 파일은 형식(items.*.confirmed)만 읽고 처방 모듈 코드는 불러오지 않는다.
- 사진: 환자 칸 `slide_h5`(팀 모듈 1 형식 .h5 경로)가 있으면 그 사진으로 비교한다. 없으면 가상 병원 환자의 원래 TCGA
  슬라이드 특징(대응표로 찾은 검색 DB의 저장값, 4-B 단독 화면 시연과 같은 방식)을 쓴다. 둘 다 없으면 임상 조건과 나이로 순위를 매긴다.
  4-B 종양 타일 규칙을 통과하는 타일이 없으면 조직 전체 타일로 대신하고 결과에 주의 문구를 붙인다
  (다른 병원 슬라이드에서 흔함: BCNB 외부 검증에서 44%).
- 필요한 것: db/hoptimus_v7/ 검색 DB (레포에 있음), 파이썬 패키지 numpy · pandas (h5 검색은 h5py).
- 끄는 환자: 선행항암 환자, 생검 단계(BCNB) 환자. 둘 다 검색 기준(수술 전 치료 없이 절제한 조직의 pT · pN)과 맞지 않는다.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import os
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
# 가상 병원 번호(VH-T…) ↔ TCGA 바코드 대응표. 비공개라 git에 올리지 않음 (local/은 .gitignore). 없으면 번호 없이 보여 줌
# 가상 병원 번호(VH-T…) ↔ TCGA 바코드 대응표와 가상 병원 슬라이드 특징: 처방 모듈 가상 병원 폴더의 local/ (TCGA 공개 자료라
# git에 올림, design.md 2026-12-17). 예전처럼 이 모듈 local/에 사본을 두면 그걸 먼저 쓴다. 없으면 번호 · 사진 없이 보여 줌
VH_LOCAL = HERE.parent / "prescription" / "data" / "virtual_hospital" / "local"
SOURCE_MAP = Path(os.environ.get("SC_SOURCE_MAP") or next(
    (p for p in (HERE / "local" / "source_map.csv", VH_LOCAL / "source_map.csv") if p.is_file()), VH_LOCAL / "source_map.csv"))
VH_FEATURES = Path(os.environ.get("SC_VH_FEATURES", VH_LOCAL / "features" / "tcga_hoptimus0.npz"))
BIOPSY_REASON = "수술 후 환자만 (생검 단계 · 비활성)"

MODULE = {"id": "similar_cases", "title": "병리적 유사 환자 조회", "kind": "predict", "stage": None, "owner": "D"}

_db = None


def vh_numbers() -> dict:
    """TCGA 바코드 → 가상 병원 번호. 대응표가 없으면 빈 dict"""
    if not SOURCE_MAP.is_file():
        return {}
    with SOURCE_MAP.open(encoding="utf-8") as f:
        return {r["source_id"]: r["vp_id"] for r in csv.DictReader(f) if str(r.get("dataset", "TCGA")).startswith("TCGA")}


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
    # 가상 병원 환자는 원래 TCGA 환자라 검색 DB에 자기 자신이 있다. 자기 자신은 빼고 찾는다 (12/17: VH-T0027이 1위로 자기를 찾음)
    vh = vh_numbers()
    self_pids = [pid for pid, v in vh.items() if v == patient.get("id")]
    vec, basis = None, "임상 조건 + 나이 (사진 없음)"
    if patient.get("slide_h5"):
        info = api.embed_h5_info(patient["slide_h5"])  # 종양 타일이 없으면 조직 전체 타일 (주의 문구가 붙음)
        query["slide_tiles"] = info["tiles"]
        vec, basis = api.query_vector(_db, info["vector"]), "사진 + 나이"
    else:
        vec, tiles = own_slide_vector(self_pids, api)
        if vec is not None:
            query["slide_tiles"] = tiles
            basis = "사진 + 나이"
    res = api.find_similar(_db, query, vec, K, exclude_pids=self_pids)
    s = res["summary"]
    q = res["query"]
    summary = (f"{q['subtype']} 과거 환자 {q['candidates']}명 중 {s['neighbors']}명 · 비교 기준 {basis} · "
               f"재발 {s.get('recurrence', 0)}명")
    res["input"] = {"source": source, "basis": basis}
    for n in res["neighbors"]:
        n["vh_ref"] = vh.get(n["patient_ref"])
    return {"summary": summary, "data": res}


def own_slide_vector(self_pids, api=None) -> tuple:
    """가상 병원 환자의 원래 TCGA 슬라이드 특징 (기본 특징 공간). 없으면 (None, None).

    1) 검색 DB에 그 환자가 있으면 DB 저장값 (4-B 단독 화면 시연과 같은 값). DB에는 4-B 종양 타일('matched')이 있는
       슬라이드만 들어 있어 타일 종류는 늘 'matched' (retrieval/db.py).
    2) DB에 없으면 가상 병원 슬라이드 특징(VH_FEATURES, H-optimus-0 종양 타일 평균, 없으면 전체 평균)을 DB 특징 공간으로
       바꿔 씀. 12/17 확인: 이 특징으로 DB 672명이 자기 DB 기록을 1위로 찾음 666명. 전체 평균이면 'all' (주의 문구가 붙음)."""
    pts = _db.pts
    for pid in self_pids:
        hit = (pts.pid == pid).to_numpy().nonzero()[0]
        if len(hit):
            return _db.emb[_db.default_embedding()][int(hit[0])], "matched"
    if not self_pids or not VH_FEATURES.is_file():
        return None, None
    import numpy as np
    z = np.load(VH_FEATURES, allow_pickle=False)
    names = [str(n) for n in z["names"]]
    for pid in self_pids:
        cand = [i for i, n in enumerate(names) if n[:12] == pid]
        cand = sorted(cand, key=lambda i: (not names[i].endswith("DX1"), names[i]))   # 진단 슬라이드 DX1 먼저
        if cand:
            i = cand[0]
            vec = (api or _api()).query_vector(_db, z["vectors"][i].astype(float))
            return vec, ("matched" if str(z["pooling"][i]) == "mean_tumor" else "all")
    return None, None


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

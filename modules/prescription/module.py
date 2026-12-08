"""처방 추천 (mini) 연결. 입력 → 바이오마커 → 확정 → 지침 검색 · 추천 · 급여.

이 폴더(modules/prescription/)가 team_project_mini 리포지토리 그대로다 (git subtree, 맞추는 법: modules/README.md).
이 파일만 통합 리포지토리 것이고, mini 코드는 고치지 않고 불러 쓴다.

- 입력: 환자의 차트 폴더 `<사례>/expected/`의 confirmed_state.json(의사 확정값)과 patient_state.json(검사 권고용).
  사례 이름은 patient["chart_ref"], 없으면 patient["id"]. 차트가 없는 환자는 버튼을 끈다.
- 실행: mini run_flow와 같은 일 (screen2.Recommender: C retrieve_for_recommend → B recommend, llm/config.toml [recommend]).
  결과는 data/app/runs/cdss/<사례>/c1.json에 두고, 있으면 다시 쓴다 (git 제외).
- 필요한 것 (git에 없음, 원래 mini 폴더에서 복사): data/qdrant_db/, data/reimbursement/의 청크 · index_status.json.
  LLM: 환경 변수 CDSS_LLM_HOST (예: http://127.0.0.1:11435 = GPU 서버 SSH 터널). 없으면 이 PC의 Ollama.
- 앞 모듈 결과(림프절 · 재발 · 유사 환자)는 아직 추천에 쓰지 않는다 (B recommend 입력에 칸이 없음).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE_DIRS = (
    HERE / "data" / "virtual_hospital" / "tcga" / "charts",
    HERE / "data" / "virtual_hospital" / "tcga_recur" / "charts",
    HERE / "data" / "virtual_hospital" / "local" / "bcnb" / "charts",
    HERE / "tests" / "fixtures" / "virtual_charts",
)
RUN_DIR = HERE / "data" / "app" / "runs" / "cdss"
VERSION = 1   # 차트의 정답 확정 파일을 v1로 본다 (mini run_flow와 같음)

MODULE = {"id": "prescription", "title": "처방 추천 (mini)", "kind": "recommend", "stage": None, "owner": "공동"}


def case_dir(patient: dict) -> Path | None:
    """환자의 차트 expected/ 폴더. 확정 파일이 없으면 None."""
    ref = patient.get("chart_ref") or patient["id"]
    for base in CASE_DIRS:
        folder = base / ref / "expected"
        if (folder / "confirmed_state.json").is_file() and (folder / "patient_state.json").is_file():
            return folder
    return None


def check(patient: dict) -> str | None:
    if case_dir(patient) is None:
        return "확정 상태 없음 · 비활성"
    return None


def run(patient: dict, results: dict) -> dict:
    folder = case_dir(patient)
    ref = folder.parent.name
    out = recommend(ref, _load(folder / "confirmed_state.json"), _load(folder / "patient_state.json"))
    return summarize(ref, out, results)


def recommend(ref: str, confirmed_state: dict, patient_state: dict) -> dict:
    """mini 화면 2와 같은 추천 결과 {recommendation, ranked, shown, schema_errors, seconds, ...}. 저장된 결과가 있으면 그것."""
    if str(HERE) not in sys.path:
        sys.path.append(str(HERE))   # mini 코드는 자기 폴더 기준 `from src. ...`
    from src.app.script import screen1 as s1
    from src.app.script import screen2 as s2

    rec = s2.Recommender(s1.load_bm(), rec_dir=RUN_DIR, host=os.environ.get("CDSS_LLM_HOST"))
    out, _stale = rec.saved(ref, VERSION)
    if out is None:
        job = {"stage": "검색", "started": time.time(), "model": rec.model}
        rec._run(job, ref, VERSION, confirmed_state, patient_state)   # mini run_flow.run_case와 같은 호출
        if job["stage"] != "done":
            raise RuntimeError(f"처방 추천 실패 ({job.get('stage')}): {job.get('error')}")
        out, _stale = rec.saved(ref, VERSION)
    return out


def summarize(ref: str, out: dict, results: dict) -> dict:
    """화면 · 통합 리포트용 {summary, data}. 공고 원문이 들어갈 수 있는 급여 사유 글은 화면에만 쓰고 저장 위치는 runs/ (git 제외)."""
    recommendation = out["recommendation"]
    shown = out["ranked"][: out.get("shown", 5)]
    options = [{
        "rank": i + 1,
        "therapy": o.get("therapy"),
        "drugs": o.get("drugs") or [],
        "evidence": o.get("evidence"),
        "reimbursement": o.get("reimbursement"),
        "reimbursement_reason": o.get("reimbursement_reason"),
        "citations": o.get("citations") or [],
    } for i, o in enumerate(shown)]
    if options:
        summary = f"처방 후보 {len(options)}안 · 1안 {options[0]['therapy']}"
    else:
        summary = recommendation.get("out_of_scope_reason") or "처방 후보 없음"
    return {"summary": summary, "data": {
        "chart_ref": ref,
        "model": recommendation.get("model"),
        "options": options,
        "supportive_options": [o.get("therapy") for o in recommendation.get("supportive_options") or []],
        "tests_needed": recommendation.get("tests_needed") or [],
        "out_of_scope_reason": recommendation.get("out_of_scope_reason"),
        "schema_errors": len(out.get("schema_errors") or []),
        "seconds": out.get("seconds"),
        "upstream_results": sorted(k for k in results if k not in ("prescription", "report")),
    }}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

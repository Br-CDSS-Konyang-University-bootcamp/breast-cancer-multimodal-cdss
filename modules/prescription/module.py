"""처방 추천 (mini) 연결. 화면 1 처방 조건 확정 → 화면 2 처방 추천 · 선택을 mini 화면 그대로 쓴다.

이 폴더(modules/prescription/)가 team_project_mini 리포지토리 그대로다 (git subtree, 맞추는 법: modules/README.md).
이 파일만 통합 리포지토리 것이고, mini 코드는 고치지 않는다.

- 화면: mini 화면 서버(src/app/script/screen1.py)를 이 폴더에서 따로 띄우고, 통합 화면이 그 화면을 작업 영역 안에 연다
  (web/modules/prescription/). 화면 1에서 [확정]하면 mini가 화면 2로 넘어가 추천을 만들고 의사가 처방을 고른다.
  mini에서 화면을 고치면 subtree pull만으로 여기도 같아진다.
- 서버 주소: http://127.0.0.1:<CDSS_MINI_PORT, 기본 8511>. 이미 떠 있으면 그대로 쓰고, 없으면 처음 열 때 띄운다.
  mini 개발용 화면 서버(기본 8501)와 겹치지 않게 포트를 다르게 둔다.
- LLM: 환경 변수 CDSS_LLM_HOST (예: http://127.0.0.1:11435 = GPU 서버 SSH 터널)를 mini --llm-host로 넘긴다.
- run(): 화면 주소와, mini가 저장한 최신 확정(v<n>) · 추천 · 의사 선택을 읽어 요약한다 (통합 리포트용).
  저장 위치는 mini 기본값: data/input/confirmed/, data/app/recommendations/, data/app/decisions/ (모두 git 제외).
- 검색 색인(Qdrant 로컬)은 한 프로세스만 열 수 있어서, 추천은 mini 화면 서버만 만든다 (이 파일은 파일만 읽음).
"""
from __future__ import annotations

import atexit
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE_DIRS = (
    HERE / "tests" / "fixtures" / "virtual_charts",
    HERE / "data" / "virtual_hospital" / "tcga" / "charts",
    HERE / "data" / "virtual_hospital" / "tcga_recur" / "charts",
    HERE / "data" / "virtual_hospital" / "local" / "bcnb" / "charts",
)
CONFIRMED_DIR = HERE / "data" / "input" / "confirmed"
REC_DIR = HERE / "data" / "app" / "recommendations"
DECISION_DIR = HERE / "data" / "app" / "decisions"
SCREEN_HOST = "127.0.0.1"
SCREEN_PORT = int(os.environ.get("CDSS_MINI_PORT", "8511"))
SHOWN = 5

MODULE = {"id": "prescription", "title": "처방 추천 (mini)", "kind": "recommend", "stage": None, "owner": "공동"}

_server: subprocess.Popen | None = None


def has_chart(patient: dict) -> bool:
    """mini 화면 1이 여는 사례 폴더: <폴더>/chart.txt + expected/patient_state.json.
    폴더 이름은 chart_ref (재발 장면은 환자 ID VH-T0043-R, 폴더 VH-T0043). mini 사례 이름 · 저장 위치는 환자 ID."""
    folder = patient.get("chart_ref") or patient["id"]
    return any((d / folder / "chart.txt").is_file() and (d / folder / "expected" / "patient_state.json").is_file()
               for d in CASE_DIRS)


def check(patient: dict) -> str | None:
    if not has_chart(patient):
        return "mini 차트 없음 · 비활성"
    return None


def run(patient: dict, results: dict) -> dict:
    ref = patient["id"]
    url = ensure_screen()
    data = {"case": ref, "screen_url": f"{url}/?case={ref}", **saved_state(ref)}
    return {"summary": summary_text(data), "data": data}


def ensure_screen() -> str:
    """mini 화면 서버 주소. 떠 있지 않으면 이 폴더에서 띄우고 열릴 때까지 기다린다."""
    global _server
    url = f"http://{SCREEN_HOST}:{SCREEN_PORT}"
    if _port_open():
        return url
    if _server is None or _server.poll() is not None:
        cmd = [sys.executable, "-m", "src.app.script.screen1", "--port", str(SCREEN_PORT),
               "--cases", *[str(d) for d in CASE_DIRS if d.is_dir()]]
        if os.environ.get("CDSS_LLM_HOST"):
            cmd += ["--llm-host", os.environ["CDSS_LLM_HOST"]]
        _server = subprocess.Popen(cmd, cwd=HERE)
        atexit.register(_server.terminate)
    for _ in range(60):
        if _port_open():
            return url
        if _server.poll() is not None:
            raise RuntimeError(f"mini 화면 서버가 시작하지 못함 (종료 코드 {_server.returncode}). 통합 서버 창의 로그를 보세요")
        time.sleep(0.5)
    raise RuntimeError("mini 화면 서버가 30초 안에 열리지 않음")


def saved_state(ref: str) -> dict:
    """mini가 저장한 최신 확정 버전 · 그 버전의 추천 · 의사 선택."""
    version = _latest(CONFIRMED_DIR / ref, "v")
    out = {"confirmed_version": version, "options": [], "decision": None, "out_of_scope_reason": None}
    if version is None:
        return out
    rec = _read(REC_DIR / ref / f"c{version}.json")
    if rec:
        out["model"] = rec["recommendation"].get("model")
        out["out_of_scope_reason"] = rec["recommendation"].get("out_of_scope_reason")
        out["options"] = [{"rank": i + 1, "therapy": o.get("therapy"), "evidence": o.get("evidence"),
                           "reimbursement": o.get("reimbursement")}
                          for i, o in enumerate(rec["ranked"][: rec.get("shown", SHOWN)])]
    decision_version = _latest(DECISION_DIR / ref, "v")
    decision = _read(DECISION_DIR / ref / f"v{decision_version}.json") if decision_version else None
    if decision and (decision.get("confirmed_state_ref") or {}).get("version") == version:
        out["decision"] = {"action": decision.get("action"), "therapy": decision.get("therapy"),
                           "selected_rank": decision.get("selected_rank"), "decided_at": decision.get("decided_at")}
    return out


def summary_text(data: dict) -> str:
    if data["confirmed_version"] is None:
        return "화면 1 확정 전"
    head = f"v{data['confirmed_version']} 확정"
    if data["decision"]:
        d = data["decision"]
        return f"{head} · 의사 선택: {d['therapy'] or d['action']}"
    if data["options"]:
        return f"{head} · 처방 후보 {len(data['options'])}안 · 1안 {data['options'][0]['therapy']}"
    if data["out_of_scope_reason"]:
        return f"{head} · {data['out_of_scope_reason']}"
    return f"{head} · 추천 전 (화면 2에서 만듦)"


def _port_open() -> bool:
    try:
        with socket.create_connection((SCREEN_HOST, SCREEN_PORT), timeout=0.3):
            return True
    except OSError:
        return False


def _latest(folder: Path, prefix: str) -> int | None:
    nums = [int(m.group(1)) for p in folder.glob(f"{prefix}*.json") if (m := re.fullmatch(rf"{prefix}(\d+)\.json", p.name))]
    return max(nums) if nums else None


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

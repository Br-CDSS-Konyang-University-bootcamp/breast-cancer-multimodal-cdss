"""사이드바 모듈 목록 · 실행 조건 확인 · 실행과 결과 저장.

모듈 하나 = modules/<id>/module.py 파일 하나 (약속은 modules/README.md).
파일 경로로 불러오므로 모듈마다 안쪽 패키지 이름(src 등)이 같아도 서로 부딪히지 않는다.
"""
from __future__ import annotations

import importlib.util
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
MODULES_DIR = ROOT / "modules"
RUNS_DIR = ROOT / "runs"

# 사이드바 순서 = 치료 순서. 통합 리포트(report)는 앞 모듈 결과를 읽으므로 맨 끝
ORDER = ("lymph_node", "recurrence", "similar_cases", "prescription", "report")
REQUIRED = ("id", "title", "kind", "stage", "owner")
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


class NotRunnable(Exception):
    """check()가 이유를 돌려준 모듈을 실행하려 할 때."""


def load(module_id: str) -> ModuleType:
    path = MODULES_DIR / module_id / "module.py"
    spec = importlib.util.spec_from_file_location(f"cdss_module_{module_id}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_all() -> dict[str, ModuleType]:
    return {module_id: load(module_id) for module_id in ORDER}


def listing(modules: dict[str, ModuleType], patient: dict) -> list[dict]:
    """사이드바에 그릴 목록. disabled_reason이 있으면 버튼을 끄고 그 이유를 보인다."""
    out = []
    for mod in modules.values():
        info = {key: mod.MODULE[key] for key in REQUIRED}
        info["disabled_reason"] = mod.check(patient)
        out.append(info)
    return out


def results(patient_id: str) -> dict[str, dict]:
    """그 환자로 지금까지 실행한 모듈 결과 {모듈 id: 결과}."""
    folder = _run_dir(patient_id)
    if not folder.is_dir():
        return {}
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}


def run(modules: dict[str, ModuleType], module_id: str, patient: dict) -> dict:
    """모듈을 실행하고 runs/<환자>/<모듈>.json에 저장한다. 처방 · 리포트는 앞 결과를 results로 받는다."""
    mod = modules[module_id]
    reason = mod.check(patient)
    if reason:
        raise NotRunnable(reason)
    out = mod.run(patient, results(patient["id"]))
    if not (isinstance(out, dict) and isinstance(out.get("summary"), str) and isinstance(out.get("data"), dict)):
        raise TypeError(f"{module_id}.run()은 {{'summary': str, 'data': dict}}를 돌려줘야 한다")
    record = {
        "module": module_id,
        "patient_id": patient["id"],
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "summary": out["summary"],
        "data": out["data"],
    }
    folder = _run_dir(patient["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{module_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def _run_dir(patient_id: str) -> Path:
    if not SAFE_ID.match(patient_id):
        raise ValueError(f"환자 ID 형식이 아님: {patient_id!r}")
    return RUNS_DIR / patient_id

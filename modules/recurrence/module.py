"""모듈 1 · 원격 재발 위험 예측 (담당 C).

수술 H&E → H&E로 읽히는 재발 유전자(272개) → 10년 원격 재발 확률 (저 < 5% / 중 5–10% / 고 ≥ 10%) + 유전자 type 설명.
Oncotype 검사 전 선별용 연구 추정치다 (Oncotype 결과가 아니며 항암 이득은 판단하지 않는다).
코드는 이 폴더의 module1_recurrence/ (모듈 1 리포지토리 그대로, git subtree).

이 파일은 모델을 돌리지 않는다. 미리 만든 결과를 읽어 보여 준다 (특징 추출에 GPU가 필요해서).
  - 결과 만들기 (모듈 1 리포지토리): module1_recurrence/models/scripts/c2_report_export.py
    → outputs/module1/report/{환자 ID}.json · .png 를 결과 폴더에 복사
  - 결과 폴더: 환경 변수 RECUR_RESULTS_DIR, 없으면 modules/recurrence/local/outputs (git 제외)
  - TCGA 환자는 H&E 모델 학습 환자라서 기관 단위 교차검증 값(자기 병원을 학습에서 뺀 모델)으로 만든다.
그림은 data 안에 data URI로 넣는다 → 서버가 runs/(git 제외)에 저장하고, 공용 server/를 고치지 않아도 된다.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

MODULE = {"id": "recurrence", "title": "원격 재발 위험 예측", "kind": "predict", "stage": "S5", "owner": "C"}

HERE = Path(__file__).resolve().parent
DEFAULT_RESULTS = HERE / "local" / "outputs"
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def results_dir() -> Path:
    return Path(os.environ.get("RECUR_RESULTS_DIR") or DEFAULT_RESULTS)


def check(patient: dict) -> str | None:
    # 학습 · 평가가 선행항암을 받지 않은 HR+/HER2− 조기 유방암 수술 조직 기준
    if patient.get("neoadjuvant"):
        return "선행항암 · 비활성"
    if patient.get("stage") == "전이":
        return "재발 · 전이 장면 · 비활성"
    if str(patient.get("subtype") or "—").replace("−", "-") not in ("—", "HR+/HER2-"):
        return "HR+/HER2− 환자만"
    return None


def _find(patient: dict) -> tuple[dict, Path] | None:
    for key in (patient.get("id"), patient.get("chart_ref")):
        if key and SAFE_ID.match(str(key)):
            f = results_dir() / f"{key}.json"
            if f.is_file():
                return json.loads(f.read_text(encoding="utf-8")), f
    return None


def _image(folder: Path, name: str | None) -> str | None:
    """결과 폴더 안 그림 → data URI. 없거나 폴더 밖이면 None."""
    if not name:
        return None
    root = folder.resolve()
    f = (root / name).resolve()
    if root not in f.parents or not f.is_file():
        return None
    return "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode("ascii")


def run(patient: dict, results: dict) -> dict:
    found = _find(patient)
    if found is None:
        return {"summary": "예측 결과 없음",
                "data": {"status": "no_result",
                         "reason": f"{patient.get('id')} 결과 파일 없음 ({results_dir()}). "
                                   "H&E 교차검증 값이 없는 환자이거나 결과를 아직 복사하지 않음"}}
    rec, path = found
    warnings = []
    failed = [c["label"] for c in rec.get("conditions", []) if not c["ok"]]
    if failed:
        warnings.append("실행 조건을 모두 만족하지 않는 환자입니다: " + ", ".join(failed))
    summary = f"{rec['group_label']} · 10년 원격 재발 확률 {rec['prob_10y_distant']:.1%}"
    return {"summary": summary,
            "data": {"status": "ok", "result": rec, "image": _image(path.parent, rec.get("image")), "warnings": warnings}}

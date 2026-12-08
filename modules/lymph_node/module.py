"""모듈 1 · 수술 전 림프절 전이 예측 (담당 A).

생검 H&E → 수술 후 겨드랑이 림프절 전이 확률 · 판정(저위험 / 전이 의심) + 조각별 기여 지도.
전이 개수(1–2개 vs 3개 이상)는 구분하지 못해 제공하지 않는다 (2026-11-17 결정).
모델: GenBio-PathFM 고정 + gated ABMIL, 사진만, Platt 보정 (m2-v2.0). 데이터: BCNB (+TCGA 외부 검증).
코드는 이 폴더의 module2_ln/ (개인 리포 seungminyum/bcnb-ln-module2, git subtree).

이 파일은 모델을 돌리지 않는다. GPU 서버에서 미리 만든 결과(module2_ln/mil/export_json.py 출력)를 읽어 보여 준다.
  - 결과 폴더: 환경변수 LN_RESULTS_DIR, 없으면 modules/lymph_node/local/outputs
    (GPU 서버 outputs/ 아래 results_json/ · contribution/ · cells/ 를 그대로 복사)
  - 환자 연결: patient["bcnb_id"] → local/patient_map.csv (patient_id,bcnb_id) → 환자 id가 "BCNB-123" 꼴이면 그대로
결과 · 그림은 BCNB에서 나온 것이라 git에 올리지 않는다 (local/은 이 폴더 .gitignore로 제외).
그림은 data 안에 data URI로 넣는다 → 서버가 runs/(git 제외)에 저장하고, 공용 server/를 고치지 않아도 된다.
GenBio AI Community License: 비상업 전용, 'Powered by GenBio AI' 표기.
"""
from __future__ import annotations

import base64
import csv
import json
import os
import re
from pathlib import Path

MODULE = {"id": "lymph_node", "title": "림프절 전이 예측", "kind": "predict", "stage": "S2", "owner": "A"}

HERE = Path(__file__).resolve().parent
DEFAULT_RESULTS = HERE / "local" / "outputs"
SPLITS = ("test", "val")          # 시연은 테스트 세트 환자만 권장 (학습 · 검증 환자는 결과가 낙관적)
PID = re.compile(r"^\d+$")


def results_dir() -> Path:
    return Path(os.environ.get("LN_RESULTS_DIR") or DEFAULT_RESULTS)


def bcnb_id(patient: dict) -> str | None:
    """팀 환자 → BCNB 환자 번호(숫자 문자열). 못 찾으면 None."""
    pid = patient.get("bcnb_id")
    if pid is None:
        table = results_dir().parent / "patient_map.csv"
        if not table.is_file():
            table = HERE / "local" / "patient_map.csv"
        if table.is_file():
            with table.open(encoding="utf-8-sig", newline="") as f:
                pid = next((row["bcnb_id"] for row in csv.DictReader(f) if row.get("patient_id") == patient.get("id")), None)
    if pid is None and str(patient.get("id", "")).upper().startswith("BCNB-"):
        pid = str(patient["id"])[5:]
    pid = str(pid).strip().removeprefix("BCNB-") if pid is not None else None
    return pid if pid and PID.match(pid) else None


def _find(pid: str) -> tuple[dict, str] | None:
    for split in SPLITS:
        f = results_dir() / "results_json" / split / f"{pid}.json"
        if f.is_file():
            return json.loads(f.read_text(encoding="utf-8")), split
    return None


def _image(uri: str | None) -> str | None:
    """outputs/ 기준 상대 경로 → data URI. 파일이 없거나 경로가 결과 폴더 밖이면 None."""
    if not uri:
        return None
    root = results_dir().resolve()
    f = (root / uri).resolve()
    if root not in f.parents or not f.is_file():
        return None
    mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode("ascii")


def check(patient: dict) -> str | None:
    return None


def run(patient: dict, results: dict) -> dict:
    pid = bcnb_id(patient)
    found = _find(pid) if pid else None
    if found is None:
        reason = ("BCNB 환자 번호가 연결되지 않음 (patient_map.csv 또는 bcnb_id)" if pid is None
                  else f"BCNB-{pid} 결과 파일 없음 ({results_dir()})")
        return {"summary": "예측 결과 없음", "data": {"status": "no_result", "reason": reason}}

    rec, split = found
    cell = rec.get("cell_composition") or None
    images = {
        "slide": _image((rec.get("slide_image") or {}).get("uri")),
        "raised": _image((rec.get("evidence") or {}).get("raised_uri")),
        "lowered": _image((rec.get("evidence") or {}).get("lowered_uri")),
        "topk": _image(rec.get("topk_uri")),
        "cells": _image(cell.get("image_uri")) if cell else None,
    }
    warnings = []
    if split != "test":
        warnings.append(f"이 환자는 {split} 세트 환자라 결과가 실제보다 좋게 나올 수 있음 (시연은 테스트 세트 환자 권장)")
    cn = patient.get("imaging_cN")
    if cn and cn != "cN0":
        warnings.append(f"영상 {cn}: 이 모델은 영상 림프절 음성(cN0) 환자로만 학습해 이 환자에게는 맞지 않을 수 있음")
    if patient.get("neoadjuvant"):
        warnings.append("선행항암 환자: 예측은 선행항암 전 생검 기준이며, 선행항암 뒤 림프절 상태를 예측하지 않음")

    summary = f"{rec['risk_label']} · 전이 확률 {rec['p_node_positive']:.0%} (기준 {rec['threshold']:.0%})"
    data = {"status": "ok", "bcnb_id": f"BCNB-{pid}", "split": split, "result": rec,
            "images": images, "warnings": warnings}
    return {"summary": summary, "data": data}

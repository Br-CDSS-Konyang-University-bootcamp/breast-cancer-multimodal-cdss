"""모듈 1 · 수술 전 림프절 전이 예측 (담당 A).

생검 H&E → 수술 후 겨드랑이 림프절 전이 확률 · 판정(저위험 / 전이 의심) + 조각별 기여 지도.
전이 개수(1–2개 vs 3개 이상)는 구분하지 못해 제공하지 않는다 (2026-11-17 결정).
모델: GenBio-PathFM 고정 + gated ABMIL, 사진만, Platt 보정 (m2-v2.0). 데이터: BCNB (+TCGA 외부 검증).
코드는 이 폴더의 module2_ln/ (개인 리포 seungminyum/bcnb-ln-module2, git subtree).

이 파일은 모델을 돌리지 않는다. GPU 서버에서 미리 만든 결과(module2_ln/mil/export_json.py 출력)를 읽어 보여 준다.
  - 결과 폴더: 환경변수 LN_RESULTS_DIR, 없으면 modules/lymph_node/local/outputs
    (GPU 서버 outputs/ 아래 results_json/ · contribution/ · cells/ 를 그대로 복사)
  - 켜지는 환자: BCNB 가상 환자(생검 단계, source "BCNB" · ID VH-B…)만. TCGA 가상 환자는 이미 수술한 장면이라
    실제 림프절 결과가 차트에 있고 결과 파일도 없어서 버튼을 끈다 (2026-12-09 팀 합의).
  - 환자 연결 (먼저 찾은 것): patient["bcnb_id"] → local/patient_map.csv (patient_id,bcnb_id)
    → 가상 병원 연결표 modules/prescription/data/virtual_hospital/local/bcnb/source_map.csv (vp_id,source_id;
      git 제외, BCNB 가상 환자를 만들면 생김. 다른 곳이면 환경변수 LN_SOURCE_MAP) → 환자 id가 "BCNB-123" 꼴이면 그대로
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
SOURCE_MAP = HERE.parent / "prescription" / "data" / "virtual_hospital" / "local" / "bcnb" / "source_map.csv"
OFF_REASON = "생검 단계(BCNB) 환자만"


def results_dir() -> Path:
    return Path(os.environ.get("LN_RESULTS_DIR") or DEFAULT_RESULTS)


def source_map() -> Path:
    return Path(os.environ.get("LN_SOURCE_MAP") or SOURCE_MAP)


def _lookup(table: Path, key_col: str, val_col: str, keys: tuple) -> str | None:
    if not table.is_file():
        return None
    with table.open(encoding="utf-8-sig", newline="") as f:
        return next((row.get(val_col) for row in csv.DictReader(f) if row.get(key_col) in keys), None)


def is_bcnb(patient: dict) -> bool:
    """BCNB(생검 단계) 환자인지: 출처가 BCNB이거나, BCNB 번호를 직접 받았거나, ID가 VH-B… · BCNB-… 꼴"""
    pid = str(patient.get("id", "")).upper()
    return (patient.get("source") == "BCNB" or patient.get("bcnb_id") is not None
            or pid.startswith("VH-B") or pid.startswith("BCNB-"))


def bcnb_id(patient: dict) -> str | None:
    """팀 환자 → BCNB 환자 번호(숫자 문자열). 못 찾으면 None."""
    keys = tuple(k for k in (patient.get("id"), patient.get("chart_ref")) if k)
    pid = patient.get("bcnb_id")
    if pid is None:
        table = results_dir().parent / "patient_map.csv"
        if not table.is_file():
            table = HERE / "local" / "patient_map.csv"
        pid = _lookup(table, "patient_id", "bcnb_id", keys)
    if pid is None:
        pid = _lookup(source_map(), "vp_id", "source_id", keys)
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
    # 수술 전 생검 사진으로 수술 후 림프절 전이를 미리 예측하는 모듈이라 생검 단계(BCNB) 환자에게만 켠다
    return None if is_bcnb(patient) else OFF_REASON


def run(patient: dict, results: dict) -> dict:
    pid = bcnb_id(patient)
    found = _find(pid) if pid else None
    if found is None:
        reason = (f"BCNB 환자 번호를 찾지 못함 (가상 병원 연결표 {source_map()} 또는 patient_map.csv)" if pid is None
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
    # 선행항암 경고는 내지 않는다: 가상 병원은 수술 기록이 없으면 setting.phase를 neoadjuvant로 두어
    # BCNB(수술 전 생검) 환자가 모두 neoadjuvant로 오기 때문 (2026-12-09)

    summary = f"{rec['risk_label']} · 전이 확률 {rec['p_node_positive']:.0%} (기준 {rec['threshold']:.0%})"
    data = {"status": "ok", "bcnb_id": f"BCNB-{pid}", "split": split, "result": rec,
            "images": images, "warnings": warnings}
    return {"summary": summary, "data": data}

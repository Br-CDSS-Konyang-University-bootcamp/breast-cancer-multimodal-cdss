"""환자 명단 (사이드바의 환자 고르기 · 환자 바).

지금은 샘플 가명 환자 3명(sample_patients.json)이다. 가상 병원(처방 모듈 안 virtual_hospital)의 DB를 붙일 때
이 파일의 두 함수만 바꾸면 된다. 환자 한 명의 칸은 README.md의 "환자 정보" 표를 따른다.
"""
from __future__ import annotations

import json
from pathlib import Path

SAMPLE = Path(__file__).with_name("sample_patients.json")


def list_patients() -> list[dict]:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def get(patient_id: str) -> dict | None:
    return next((p for p in list_patients() if p["id"] == patient_id), None)

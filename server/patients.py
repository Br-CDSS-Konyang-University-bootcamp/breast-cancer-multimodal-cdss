"""환자 명단 (사이드바의 환자 고르기 · 환자 바).

가상 병원 환자 전부다 (처방 모듈 안 modules/prescription/data/virtual_hospital/, mini가 만든 가상 차트).
- tcga/charts        TCGA 수술 후 장면 (리포지토리에 있음)
- tcga_recur/charts  TCGA 재발 · 전이 장면 (리포지토리에 있음, ID 끝이 -R)
- local/bcnb/charts  BCNB 생검 · 선행항암 전 장면 (재배포 금지라 git 제외, 각자 컴퓨터에 있을 때만 나옴)
환자 ID는 mini와 같은 patient_ref다. 칸은 README.md의 "환자 정보" 표를 따른다.
차트 폴더는 서버를 켤 때 한 번 읽는다 (차트를 더하면 서버를 다시 켠다).
"""
from __future__ import annotations

import json
from functools import cache
from pathlib import Path

VH = Path(__file__).resolve().parents[1] / "modules" / "prescription" / "data" / "virtual_hospital"
# (차트 폴더, 출처 이름, 현재 단계, 단계 이름)
SOURCES = (
    (VH / "tcga" / "charts", "TCGA", "S5", "수술 후 병리"),
    (VH / "tcga_recur" / "charts", "TCGA 재발", "전이", "재발 · 전이 치료"),
    (VH / "local" / "bcnb" / "charts", "BCNB", "S2", "진단 · 생검"),
)
# 화면에 보이는 조직형 이름 (한국어(원어)). 코드는 팀 사전 field_vocab.csv의 diagnosis.histology 값 5개
HISTOLOGY = {"IDC": "침윤성 유관암(IDC)", "ILC": "침윤성 소엽암(ILC)", "invasive_NOS": "침윤성 유방암(NOS)",
             "mucinous": "점액암(mucinous)", "metaplastic": "화생암(metaplastic)"}


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _patient(folder: Path, source: str, stage: str, stage_label: str) -> dict:
    state = _read(folder / "expected" / "patient_state.json")
    confirmed_file = folder / "expected" / "confirmed_state.json"
    items = _read(confirmed_file)["items"] if confirmed_file.is_file() else {}

    def value(key: str):
        return (items.get(key) or {}).get("confirmed")

    histology = value("histology")
    return {
        "id": state["patient_ref"],
        "chart_ref": folder.name,   # 차트 폴더 이름 (재발 장면은 ID와 다름: VH-T0043-R → VH-T0043)
        "source": source,
        "sex": value("sex"),
        "age": value("age_at_index") or (state["fields"].get("at_index") or {}).get("age"),
        "histology": HISTOLOGY.get(histology, histology or "—"),
        "subtype": value("subtype") or "—",
        "stage": stage,
        "stage_label": stage_label,
        "neoadjuvant": value("setting.phase") == "neoadjuvant",
    }


@cache
def _all() -> tuple[dict, ...]:
    out = []
    for charts, *info in SOURCES:
        if charts.is_dir():
            out += [_patient(d, *info) for d in sorted(charts.iterdir())
                    if (d / "expected" / "patient_state.json").is_file()]
    return tuple(out)


def list_patients() -> list[dict]:
    return list(_all())


def get(patient_id: str) -> dict | None:
    return next((p for p in _all() if p["id"] == patient_id), None)

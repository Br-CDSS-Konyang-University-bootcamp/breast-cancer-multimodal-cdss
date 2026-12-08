"""모듈 2 · 수술 전 림프절 전이 예측 (담당 A).

생검 H&E (+임상) → 림프절 전이 확률, 3구간 (N0 / 1–2개 / 3개 이상). 데이터: BCNB (+TCGA 외부 검증).
지금은 자리 표시 결과만 낸다. 모델을 붙일 때 run()을 바꾼다 (약속: modules/README.md).
"""

MODULE = {"id": "lymph_node", "title": "림프절 전이 예측", "kind": "predict", "stage": None, "owner": "A"}


def check(patient: dict) -> str | None:
    return None


def run(patient: dict, results: dict) -> dict:
    return {"summary": "모델 연결 전 (자리 표시 결과)", "data": {"status": "placeholder"}}

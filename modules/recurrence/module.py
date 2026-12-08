"""모듈 1 · 원격 재발 위험 예측 (담당 C).

H&E → H&E로 읽히는 재발 유전자 → 10년 원격 재발 위험 (Oncotype 검사 권고 근거).
데이터: TCGA-BRCA (H&E + RNA), METABRIC · SCAN-B (RNA + 원격 재발).
코드는 이 폴더의 module1_recurrence/ (모듈 1 리포지토리 그대로, git subtree).
지금은 자리 표시 결과만 낸다. 모델을 붙일 때 run()을 바꾼다 (약속: modules/README.md).
"""

MODULE = {"id": "recurrence", "title": "원격 재발 위험 예측", "kind": "predict", "stage": None, "owner": "C"}


def check(patient: dict) -> str | None:
    # 학습 코호트가 선행항암을 받지 않은 환자라서 선행항암 환자는 쓰지 않는다
    if patient.get("neoadjuvant"):
        return "선행항암 · 비활성"
    return None


def run(patient: dict, results: dict) -> dict:
    return {"summary": "모델 연결 전 (자리 표시 결과)", "data": {"status": "placeholder"}}

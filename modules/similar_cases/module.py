"""모듈 4-B · 병리적 유사 환자 조회, 파트 2 수술 후 치료 참고 (담당 D).

절제 H&E 슬라이드 벡터 + 임상 정보 → 비슷한 과거 환자 k명과 그들이 받은 치료 · 경과. 데이터: TCGA-BRCA.
지금은 자리 표시 결과만 낸다. 검색을 붙일 때 run()을 바꾼다 (약속: modules/README.md).
"""

MODULE = {"id": "similar_cases", "title": "병리적 유사 환자 조회", "kind": "predict", "stage": None, "owner": "D"}


def check(patient: dict) -> str | None:
    # 검색 기준이 치료 전 절제 조직이라 선행항암 환자는 쓰지 않는다 (계획서 2-6)
    if patient.get("neoadjuvant"):
        return "선행항암 · 비활성"
    return None


def run(patient: dict, results: dict) -> dict:
    return {"summary": "검색 연결 전 (자리 표시 결과)", "data": {"status": "placeholder"}}

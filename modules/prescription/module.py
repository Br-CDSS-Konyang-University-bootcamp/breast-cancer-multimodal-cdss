"""처방 추천 (mini). 입력 → 바이오마커 → 확정 → 지침 검색 · 추천 · 급여.

이 폴더(modules/prescription/)가 team_project_mini 리포지토리 그대로다 (git subtree, 맞추는 법: modules/README.md).
mini 코드는 자기 폴더를 기준으로 `from src. ...`를 쓰므로, 연결할 때 이 파일이 이 폴더를 sys.path에 넣고 mini 함수를 부른다.
앞 모듈 결과(림프절 · 재발 · 유사 환자)는 results로 받는다.
지금은 자리 표시 결과만 낸다 (약속: modules/README.md).
"""

MODULE = {"id": "prescription", "title": "처방 추천 (mini)", "kind": "recommend", "stage": None, "owner": "공동"}


def check(patient: dict) -> str | None:
    return None


def run(patient: dict, results: dict) -> dict:
    return {
        "summary": "처방 모듈 연결 전 (자리 표시 결과)",
        "data": {"status": "placeholder", "upstream_results": sorted(k for k in results if k != "prescription")},
    }

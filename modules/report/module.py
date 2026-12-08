"""통합 리포트 (담당 D). 앞 모듈 결과를 모아 환자 한 명의 리포트로 만든다.

지금은 각 모듈의 summary만 모은다. LLM 리포트 문장을 붙일 때 run()을 바꾼다 (약속: modules/README.md).
"""

MODULE = {"id": "report", "title": "통합 리포트", "kind": "report", "stage": None, "owner": "D"}


def check(patient: dict) -> str | None:
    return None


def run(patient: dict, results: dict) -> dict:
    summaries = {module_id: r["summary"] for module_id, r in results.items() if module_id != "report"}
    summary = f"모듈 결과 {len(summaries)}개를 모음 (리포트 문장 생성은 연결 전)" if summaries else "아직 실행한 모듈이 없음"
    return {"summary": summary, "data": {"module_summaries": summaries}}

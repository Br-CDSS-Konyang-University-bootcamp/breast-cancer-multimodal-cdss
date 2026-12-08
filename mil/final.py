"""최종 모델 설정을 한곳에 (결과 JSON · 기여 지도 · 히트맵 · 세포 구성 · 참고 정보가 같은 모델을 쓰도록)

2026-12-02 결정: 최종 모델을 H-optimus-0 사진+임상(all_hoptimus0_clin5, BCNB 테스트 AUC 0.782)에서
GenBio-PathFM 사진만(all_genbio, 0.874)으로 바꾼다. 설정 · 임계값은 검증 세트에서 정한 그대로(임계값 0.353).
조건: GenBio 논문에서 BCNB가 사전 학습 데이터에 들어갔는지 확인 (결과 해석 조건, docs 참고).
GenBio AI Community License: 비상업 전용, 결과물을 배포할 때 'Powered by GenBio AI' 표기.
"""

FINAL_RUN = "all_genbio"

MODEL_VERSIONS = {
    "all_genbio": "m2-v2.0 (GenBio-PathFM 고정 + gated ABMIL, 사진만, Platt 보정 · BCNB 학습, 비상업 전용)",
    "all_hoptimus0_clin5": "m2-v1.0 (H-optimus-0 고정 + gated ABMIL + 임상 5개, Platt 보정 · BCNB 학습, 비상업 전용)",
}

POWERED_BY = {"genbio": "Powered by GenBio AI"}


def encoder_of(run):
    """outputs/mil 폴더 이름 → encoder 이름 (all_genbio → genbio, all_hoptimus0_clin5 → hoptimus0)"""
    return run.split("_")[1]


def clinical_of(run):
    """임상 결합 모델이면 'clin5' 같은 이름, 사진만이면 None"""
    last = run.split("_")[-1]
    return last if last.startswith("clin") else None


def model_version(run):
    return MODEL_VERSIONS.get(run, f"m2 ({run})")

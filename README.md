# breast-cancer-multimodal-cdss

유방암 치료 멀티모달 임상 의사결정 지원 시스템 (**연구 · 교육용, 진단 대체 아님**).

생검 · 절제 H&E 슬라이드와 임상 정보로 치료 단계마다 필요한 판단 근거를 하나의 화면에서 보여 줍니다.
왼쪽 사이드바에서 치료 순서대로 모듈을 고르면 오른쪽 작업 영역에 그 모듈 화면이 열립니다.

| 순서 | 모듈 | 입력 → 출력 | 데이터 | 담당 |
|---|---|---|---|---|
| 1 | 림프절 전이 예측 | 생검 H&E → 수술 후 림프절 전이 확률 · 판정 (저위험 / 전이 의심) + 조각별 기여 지도 | BCNB, TCGA-BRCA | A |
| 2 | 원격 재발 위험 예측 | H&E → H&E로 읽히는 재발 유전자 → 10년 원격 재발 위험 (Oncotype 검사 권고 근거) | TCGA-BRCA, METABRIC, SCAN-B | C |
| 3 | 병리적 유사 환자 조회 | 절제 H&E + 임상 → 비슷한 과거 환자의 치료 · 경과 | TCGA-BRCA | D |
| 4 | 처방 추천 (mini) | 확정 환자 상태 → 지침 근거 처방 후보 · 급여 확인 (앞 모듈 결과 반영은 예정) | 진료 지침, 급여 기준 | 공동 |
| R | 통합 리포트 | 모든 모듈 결과 → 환자 리포트 | — | D |

폴더 구조 · 수정 규칙 · 폴더마다 하는 일은 [PROJECT.md](PROJECT.md)에 있습니다.

## 실행

파이썬 3.11 이상. 화면 껍데기는 표준 라이브러리만 씁니다 (모듈별 패키지는 각 모듈 README).

```powershell
python -m server.app
```

브라우저에서 http://127.0.0.1:8000 을 엽니다. 시험:

```powershell
python -m pip install -r requirements.txt
python -m pytest
```

## 폴더 구조

```
server/            파이썬 서버: web/ 화면을 보여 주고, 모듈 실행 · 결과를 JSON으로 줌
  app.py           서버 (python -m server.app)
  registry.py      사이드바 순서(ORDER) · 모듈 불러오기 · 실행 · 결과 저장
  patients.py      환자 명단 (가상 병원 차트 전부)
modules/<id>/      모듈별 파이썬 코드. module.py가 서버와의 약속 → modules/README.md
web/               화면 작업공간 (HTML · CSS · JS). 공용 디자인 shared/ + 모듈별 화면 modules/<id>/ → web/README.md
tests/             공통 시험: 모든 모듈이 약속을 지키는지, 서버 API, 화면 파일 규칙
runs/              실행 결과 runs/<환자>/<모듈>.json (git 제외)
```

## 환자 정보

모듈의 `check(patient)` · `run(patient, results)`와 화면의 `ctx.patient`가 받는 칸입니다. 칸을 추가할 때는 팀과 합의합니다.

| 칸 | 뜻 | 예 |
|---|---|---|
| `id` | 가상 환자 ID (mini patient_ref) | `VH-T0001`, 재발 장면 `VH-T0043-R` |
| `chart_ref` | 차트 폴더 이름 | `VH-T0043` |
| `source` | 출처 | `TCGA` · `TCGA 재발` · `BCNB` |
| `age` | 나이 | `54` |
| `histology` | 조직형 | `침윤성 유관암` |
| `subtype` | 아형 | `HR+/HER2−` |
| `stage` · `stage_label` | 현재 치료 단계 | `S3` · `치료 계획` |
| `neoadjuvant` | 선행항암 여부 | `false` |

환자는 가상 병원(`modules/prescription/data/virtual_hospital/`) 차트 전부입니다: TCGA 수술 후 692명(`S5 수술 후 병리`), TCGA 재발 장면 23명(`전이`), BCNB 971명(`S2 진단 · 생검`, 선행항암). BCNB는 재배포 금지라 git에 없고, 각자 `local/bcnb/`에 있을 때만 나옵니다. 사이드바의 [환자 찾기] 칸으로 ID · 출처 · 아형을 찾습니다. 차트는 서버를 켤 때 한 번 읽습니다.

## 데이터 원칙

- 원본 WSI, 대용량 feature(`.h5`), DB 파일은 올리지 않습니다 (`.gitignore`).
- **BCNB**는 비상업 · 재배포 금지라 원본 · 패치 · 라벨 · feature를 올리지 않고 받는 방법만 적습니다. BCNB로 학습한 모델은 **비상업 전용**입니다.
- **TCGA-BRCA**는 NIH GDC open access (인용 필요), **SCAN-B**는 CC BY 4.0, **METABRIC**은 코드만 올립니다.
- 데이터별 출처 · 라이선스 · 인용은 각 모듈 README에 적습니다.

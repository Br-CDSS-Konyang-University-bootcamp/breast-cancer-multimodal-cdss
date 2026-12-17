# 3 병리적 유사 환자 조회 (모듈 4-B, 담당 D)

새 환자와 **아형·종양 크기(pT)·림프절(pN)이 같은** TCGA-BRCA 과거 환자 중에서, 종양 사진(H&E)과 나이가 가장 비슷한 10명을 찾아 그들의 치료와 경과를 보여 줍니다.
새 확률이나 진단은 만들지 않습니다. 과거 사례이며 치료 권고가 아닙니다.

## 0. 통합 화면에서 쓰기

1. **검색 DB는 레포에 들어 있습니다** (`db/hoptimus_v7/`, 8MB: `patients.csv`, `embeddings.npz`, `debias_proj.npz`). 따로 받을 것은 없습니다.
2. **파이썬 패키지 설치 (새 컴퓨터에서 처음 한 번)**: 리포지토리 최상위에서
   ```powershell
   python -m pip install -r modules/similar_cases/requirements.txt
   ```
   꼭 필요한 것은 `numpy` · `pandas` 두 개입니다. `h5py`는 슬라이드 특징 파일(`.h5`)을 넣어 사진까지 비교할 때만 쓰지만, 위 명령이 같이 설치합니다.
   conda 환경(`team_project`)이면 `conda install -n team_project numpy pandas h5py`.
3. 리포지토리 최상위에서 서버를 켭니다: `python -m server.app`.
4. 사이드바 "병리적 유사 환자 조회" → "유사 환자 찾기". 이 환자로 찾은 적이 있으면 화면을 열 때 저장된 결과가 바로 보이고, 버튼은 "다시 찾기"가 됩니다.

- DB나 패키지가 없으면 버튼이 꺼지고 이유가 보입니다 ("검색 DB 없음 · README 참고"). 선행항암 환자와 수술 전 생검 단계(BCNB, VH-B…) 환자도 꺼집니다. 검색 기준이 수술로 얻은 pT · pN과 절제 조직이라서입니다.
- 입력: 처방 모듈에 그 환자의 확정 파일(`<차트>/expected/confirmed_state.json`)이 있으면 그 값(아형, pT, pN, 나이, 폐경, 전이 여부)을 쓰고,
  없으면 환자 정보 칸(`subtype`, `age`, 있으면 `pt` · `pn`)만 씁니다. pT · pN이 없으면 아형으로만 거릅니다.
- 사진: 아래 순서로 첫 번째로 있는 것을 써서 사진 + 나이로 순위를 매깁니다. 셋 다 없으면 임상 조건 + 나이로만 매깁니다 (사진을 지어내지 않음).
  1. 환자 칸 `slide_h5`(팀 모듈 1 형식 `.h5` 경로)
  2. 가상 병원 환자의 원래 TCGA 슬라이드 특징 중 검색 DB에 저장된 값 (4-B 단독 화면 시연과 같은 값)
  3. 검색 DB에 없는 환자는 가상 병원 슬라이드 특징 `modules/prescription/data/virtual_hospital/local/features/tcga_hoptimus0.npz`
     (H-optimus-0 종양 타일 평균). 12/17 확인: 이 특징으로 DB 환자 672명 중 666명이 자기 DB 기록을 1위로 찾음.
- 자기 자신 빼기: 가상 병원 환자는 원래 TCGA 환자라 검색 DB에 자기 기록이 있을 수 있습니다. 대응표
  `modules/prescription/data/virtual_hospital/local/source_map.csv`(VH 번호 ↔ TCGA 바코드)로 찾아 결과에서 빼고,
  찾은 환자 옆에 VH 번호를 붙입니다(`vh_ref`, 가상 병원에 없는 환자는 TCGA 바코드). 표가 없으면 번호 없이 보여 줍니다.
  - 종양 타일 규칙(종양 핵 50개 이상 타일)을 통과하는 타일이 없으면 조직 전체 타일로 대신 비교하고, 결과에 주의 문구가 붙습니다 (`query.slide_tiles: "all"`). 다른 병원 슬라이드에서 흔합니다: BCNB 외부 검증 215장 중 44%가 규칙을 통과하지 못했고, 조직 전체 타일도 무작위보다는 이웃의 증식 정도가 더 비슷했습니다.
- 결과 `data`는 `schemas/similar_patients.schema.json` 형식이고, 서버가 `runs/<환자>/similar_cases.json`에 저장합니다.
- 검수: `python modules/similar_cases/scripts/audit_results.py` (리포지토리 최상위에서). 저장된 결과마다 화면 값을 검색 DB 원본
  · 대응표와 다시 맞춰 봅니다: 찾은 환자 값, 숫자(후보 · 재발 수), 자기 자신 · VH 번호, 검색 조건(확정 파일 직접 읽기), 순위
  (사진 유사도 직접 다시 계산), 대응표 짝(검색 DB 또는 TCGA 원본 임상표). 틀린 곳은 `local/audit/`(git 제외)에 csv로 남습니다.
  화면 글자 검수는 `tests/test_panel_ui.py` (이 PC의 Chrome · Edge를 화면 없이 띄움, 없으면 건너뜀).
- 서버 연결 코드는 `module.py`, 화면은 `web/modules/similar_cases/`.

아래 1~6은 이 폴더만 따로 쓸 때입니다 (명령은 이 폴더에서).

## 1. 설치 (처음 한 번)

Python 3.10 이상. 팀 `team_project` 환경이면 아래 패키지가 대부분 이미 있습니다.

```powershell
conda install -n team_project numpy pandas jsonschema pytest h5py
```

conda를 안 쓰면 `pip install -r requirements.txt`.
`h5py`는 내 슬라이드 특징 파일(`.h5`)로 검색할 때만 필요합니다.

## 2. 따로 써 보기 (DB 준비 뒤)

| 하고 싶은 것 | 명령 |
|---|---|
| 테스트 | `python -m pytest` (65개, 몇 초) |
| 화면 띄우기 | `python app/screen4b.py` → http://127.0.0.1:8502 |
| 확정 파일로 검색 | `python scripts/query.py --confirmed examples/confirmed_state_example.json` |
| DB 환자를 새 환자처럼 검색 | `python scripts/query.py --pid TCGA-3C-AALI` |
| 슬라이드 특징까지 넣어 검색 | `python scripts/query.py --confirmed <파일> --h5 <환자>.h5` |
| 결과를 JSON으로 저장 | 위 명령 뒤에 `--json out/<이름>.json` |

- 화면은 `examples/`의 예시 파일과, 팀 레포의 화면 1 저장 파일(`data/input/confirmed/`)·가상 차트 정답(`tests/fixtures/virtual_charts/`)을 목록에 띄웁니다. 확정 파일은 `modules/prescription/`에서 찾습니다. 다른 곳이면 `--team <폴더>`.
- 화면 검색 결과는 `out/<환자>/<시각>.json`에 저장됩니다(git에 안 올라감).
- 팀 코드는 import하지 않고, 팀의 `confirmed_state` JSON 형식(`items.*.confirmed`)만 읽습니다.

## 3. 파이썬에서 직접 부르기

```python
import sys; sys.path.append("modules/similar_cases")
from retrieval.api import load, query_from_confirmed, find_similar, render_card

db = load("modules/similar_cases/db/hoptimus_v7")
res = find_similar(db, query_from_confirmed(confirmed_state), None)  # 사진 없이: 임상 조건 + 나이
print(render_card(res))  # 사람이 읽는 카드 (마크다운)
```

- 결과 형식: `schemas/similar_patients.schema.json` (버전 0.5).
- 사진도 쓰려면 `vec = query_vector(db, embed_h5("환자.h5"))`를 만들어 `None` 자리에 넣습니다. `.h5`는 팀 모듈 1 파이프라인(CellViT + H-optimus-0) 출력 형식입니다.

## 4. 폴더

| 경로 | 내용 |
|---|---|
| `retrieval/` | 검색 코드. `api.py`(입구), `search.py`(필터 + 순위), `db.py`(타일 고르기, DB 읽기), `treatment.py`(치료 요약) |
| `app/` | 4-B 화면 (표준 라이브러리 서버 + HTML 한 장) |
| `module.py` | 통합 서버 연결 (`MODULE` · `check()` · `run()`) |
| `db/hoptimus_v7/` | 검색 DB: TCGA-BRCA 673명. `patients.csv`(임상·치료·경과), `embeddings.npz`(사진 벡터), `debias_proj.npz`(새 슬라이드 보정값) |
| `schemas/` | 결과 JSON 형식 |
| `examples/` | 시험용 확정 파일 (지어낸 환자) |
| `scripts/query.py` | 명령줄 검색 |
| `scripts/` 나머지 | DB를 처음부터 다시 만드는 스크립트 (아래 5) |
| `tests/` | `python -m pytest` |

## 5. DB를 다시 만들 때만 (보통은 필요 없음)

GPU 서버와 슬라이드 약 400GB가 필요합니다.

1. `scripts/build_pool.py <팀 레포>`: 후보 환자 목록 (팀 A 수용체 변환 + B 아형 규칙)
2. `scripts/sample_cohort.py`: 400명 샘플링, 병원 단위 분할
3. `scripts/download_slides.py --out <OneDrive 밖 폴더>`: GDC에서 슬라이드 받기
4. 팀 모듈 1 파이프라인으로 `.h5` 만들기 (서버)
5. `scripts/build_db.py` → `build_learned.py` → `build_debias.py`: DB v7
6. `scripts/slim_db.py <v7 폴더> <출력 폴더>`: 레포용으로 검색에 필요한 값만 남기기 (85MB → 8MB)

평가는 `scripts/eval_outcomes.py` (병원 단위 5-fold).

## 6. 데이터 출처와 쓰지 않은 것

- **TCGA-BRCA**: GDC 공개(open-access) 데이터. 검색 DB도 이 공개 데이터로만 만들어서 팀 동의를 받아 레포에 넣었습니다 (`.npz` 금지 규칙의 예외, PROJECT.md 3-4). 경과(PFI)는 TCGA-CDR(Liu et al., *Cell* 2018).
- **사진 특징**: H-optimus-0(Bioptimus, Apache-2.0), 종양 타일은 팀 모듈 1의 CellViT 결과로 골랐습니다.
- 레포에 **넣지 않은 것**과 이유:
  - 슬라이드(`.svs`)와 타일 특징(`.h5`): 너무 큼(수백 GB).
  - METABRIC, BCNB 값과 벡터: 재배포가 금지된 데이터라 검증 숫자만 발표 자료에 씁니다.
  - 실험 스크립트(`exp_*` 등), 처음 계획의 ResNet50 파이프라인: 결과물에 안 쓰여서 개인 폴더에만 둡니다.
- 진행 경과와 결정 이유는 담당자의 작업 정리 문서에 있습니다.

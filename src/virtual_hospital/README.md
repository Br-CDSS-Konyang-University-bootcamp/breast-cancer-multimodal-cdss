# 가상 병원 환자 (virtual_hospital) — TCGA·BCNB 기반 가상 병원 DB

> A virtual hospital environment built on synthetic breast cancer patients derived from the TCGA-BRCA and BCNB datasets.

작성: 2026-11-09 (A) · 갱신: 2026-11-19. 2026-11-18까지는 별도 저장소(`seonjinj0616-cyber/virtual_patient_database_based_TCGA_and_BCNB`)에서 만들었고, 그 저장소 작업은 끝났다. 이후 작업은 이 폴더에서 한다. 그동안 한 일: [notes/progress.md](notes/progress.md)

TCGA-BRCA와 BCNB의 실제 값을 뼈대로, 데이터에 없는 칸만 근거 있는 규칙으로 채운 가상 유방암 환자다. 처방 모듈(입력 → 바이오마커 → 확정 → 지침 검색·추천·급여)을 실제 슬라이드가 붙은 환자로 끝까지 돌려 보려고 만들었다.

## 지금 상태 (2026-11-19, 인원은 2026-12-01 다시 만든 기준)

| | TCGA ① 수술 후 | TCGA ② 재발 | BCNB 수술 전 |
|---|---|---|---|
| 가상환자 | **692명** | **23명** (원격 재발 34명 중) | **971명** (1,058명 중) |
| 장면 (판정 기준일) | 실제 첫 보조 투약일과 수술 후 49일 중 빠른 날 → 보조 요법 결정 | 실제로 다음 고식 치료를 정한 날 → 고식 1차 12, 항암 1차 7, 내분비 2차 3, 내분비 1차 1 | 초진일 → 선행요법 여부 결정 |
| 차트 | 외래 경과기록 + 수술 병리 + 분자병리 | ① + 재발 경과기록 + 투약 기록 | 초진 기록 + 중심 생검 병리 + 유방 초음파 |
| 위치 | `data/virtual_hospital/tcga/` | `data/virtual_hospital/tcga_recur/` | `data/virtual_hospital/local/bcnb/` (**git 제외**, BCNB 약관) |

- 검증 V1~V4·V6, 관문 G1~G7 (입력 모듈 재현 포함) 통과. 모든 차트에 확정 상태 초안 `expected/confirmed_state.json`이 있다
- 처방 흐름 시험 (2026-11-18, 49명): 모두 오류 없이 끝까지 돌았다. 고칠 거리 8가지는 [notes/progress.md](notes/progress.md) §3
- TCGA ③ 진단 시 IV기 6명 (7명 중, `data/virtual_hospital/tcga_denovo/`): 2026-12-01에 더함
- 입력 모듈 LLM 시험 (qwen3:14b, 59명, 2026-11-18 세트): 필드 정확도 98.8%. 이 값은 **우리가 정한 형식의 차트를 얼마나 잘 읽는가**다. 차트 글은 원자료 값을 정해진 규칙과 표기 목록으로 옮겨 쓴 것이라, 표현·약어·순서가 제각각인 실제 병원 기록에서는 다를 수 있다 (아래 "한계"). 틀린 27칸 중 21칸은 "유전자 미시행" 한 줄을 놓친 같은 원인(3명 × 7칸)이다 ([notes/progress.md](notes/progress.md) 11-18)
- 가상 병원 DB (SQLite 한 파일, 아래 "가상 병원 DB"): 환자·차트·정답 JSON·슬라이드·BCNB 주석·슬라이드 벡터 1,634장을 한곳에서 읽는다

## 원칙

- **실제 값 먼저.** 없는 값만 합성하고 칸마다 `real` / `derived` / `synthetic`과 거친 규칙 id를 남긴다. 합성 근거 순위: ① 같은 환자 계산 → ② 같은 데이터 안 분포 → ③ 같은 환자 대리 지표 → ④ 문헌 → ⑤ 고정값
- **처방 모듈을 고치지 않는다.** 생성기가 처방 모듈 입력 규칙에 맞추고, 실제 값이 못 맞추면 그 환자를 뺀다. 이 폴더는 입력 모듈 규칙, B `assess`, 화면 1 초안 코드를 불러 쓰기만 한다
- **결정 시점마다 차트.** 차트에는 판정 기준일 전에 일어난 일만 쓰고, 그날부터의 값(수술 림프절, 이후 투약, 생존)은 `truth.csv`에만 둔다
- **실제 처방 기록은 참고용이다.** 2000년대 미국 처방이라 정답이 아니다. 처방이 맞는지는 `tests/fixtures/virtual_charts/`로 본다
- **BCNB에서 나온 것은 git에 올리지 않는다.** 약관상 수정본도 재배포할 수 없어서 각자 원자료를 받아 직접 만든다
- **모듈 예측값은 그 환자를 학습에 쓰지 않은 값만 붙인다.** 가상환자는 학습·시험 분할을 하지 않았지만(2026-11-10 결정, S-05), 이미지 모듈은 같은 TCGA·BCNB 환자로 학습했다. 화면에 띄우거나 처방 모듈 시험에 쓰는 예측값은 그 환자가 빠진 fold의 값(out-of-fold) 또는 시험 세트 환자의 값만 쓴다. 학습에 쓴 환자에게 전체 모델 예측을 붙이면 실제보다 좋아 보인다. 지금 상태: 원격 재발은 TCGA 가상환자에 기관 단위 교차검증 값을 쓴다 (통합 저장소 `modules/recurrence/README.md`). 림프절 전이 시연 환자 VH-B0006·VH-B0118은 BCNB 공식 시험 세트(218명) 환자다

## 가상 데이터를 얼마나 믿을 수 있나

### 환자를 고른 흐름 (2026-12-01 기준)

빠진 환자와 이유는 `data/virtual_hospital/reports/excluded.csv`(①), `tcga_recur_excluded.csv`(②), `tcga_denovo_excluded.csv`(③)에 있다. 규칙 번호는 `rules/rules.csv`.

```
TCGA-BRCA 원자료 1,098명 (source/tcga_brca_merged.csv)
  └ S-01 mini 정답 세트(크롭본): 남성·병기 불명·NOS 조직형·HER2 판정 불가·모순 기록 제외 → 838명
       + 12-01 되돌린 '전이 후 투약 없음' 28명 (source/crop_restored.csv) → 866명
     ├ 진단 시 IV기 7명 → ③ 갈래: 전이 부위 기록 없음 1명 제외 → ③ 6명
     └ ① 후보 859명
          제외 167명: S-04 H&E 진단 슬라이드 없음 83 · S-10 첫 투약이 병리 보고일(27일) 전 37
                      · S-07 HER2 원자료 모순 27 · S-02 선행요법 이력 8 · S-08 pT·pN이 X 8
                      · S-03 병기 판정 불가 2 · S-09 ER·PR 원자료 모순 2
          → ① 692명
               └ 실제 원격 재발 34명: 안트라사이클린 1회 용량 없음 8 · 국소 재발이 먼저 2
                                     · 입력 모듈 재현 차이(G7) 1 제외 → ② 23명
BCNB 원자료 1,058명
  제외 87명: S-B2 조직형 'Other type' 76 · S-B1 ER·PR·아형 모순 등 11 → BCNB 971명
```

### 칸별 실제 · 합성 비율 (TCGA ①, 692명)

`tcga/fields.csv`의 `status`·`origin`에서 센 값이다 (`real` 실제 = 원자료 값을 옮김, `derived` 계산 = 같은 환자의 실제 값으로 계산, `synthetic` 합성, `not_recorded` 기록 없음, `not_done` 시행 안 함). 칸마다 거친 규칙은 `rule_id`에 있다.

| 칸 | 실제 | 계산 | 합성 | 기록 없음 | 시행 안 함 | 실제 비율 |
|---|---:|---:|---:|---:|---:|---:|
| 성별 | 692 | – | – | – | – | 100% |
| 나이 | 692 | – | – | – | – | 100% |
| 폐경 여부 | 648 | – | 44 | – | – | 94% |
| 조직형 | 692 | – | – | – | – | 100% |
| pTNM | 457 | 235 | – | – | – | 66% |
| 병기군 | 692 | – | – | – | – | 100% |
| 양성 림프절 수 | 625 | – | – | 67 | – | 90% |
| 병의 범위 | 692 | – | – | – | – | 100% |
| 전이 부위 | 620 | 72 | – | – | – | 90% |
| 수술 가능 | – | 692 | – | – | – | 0% |
| ER | 65 | 143 | 484 | – | – | 9% |
| PR | 63 | 145 | 484 | – | – | 9% |
| HER2 IHC | 1 | 428 | 188 | 34 | 41 | 0% |
| HER2 ISH | 269 | – | 90 | 28 | 305 | 39% |
| 유전자 변이 7개 (칸 합계) | 4395 | 330 | – | – | 119 | 91% |
| 진단일 | – | 692 | – | – | – | 0% |
| 재발 상태 | – | 692 | – | – | – | 0% |
| Ki-67 | – | – | 692 | – | – | 0% |
| 조직학적 등급 | 668 | – | 24 | – | – | 97% |
| ECOG | – | – | 692 | – | – | 0% |
| **전체 칸** (17,992) | 11,271 | 3,429 | 2,698 | 129 | 465 | 63% |

- ER·PR·HER2는 **양성·음성 판정은 모두 실제 값**이다. 합성한 것은 판정 아래의 비율·Allred 점수·IHC 점수이고, 다시 판정해도 원래 판정이 나오는 값만 뽑았다 (Y-06·Y-07)
- 전부 합성인 칸은 Ki-67(Y-04)과 ECOG(Y-01) 둘뿐이고, 문헌 값(한국 자료 우선, `rules/references.csv`)에서 뽑았다
- 전부 계산인 칸: 진단일(고정 간격, D-02), 재발 상태, 수술 가능(D-13)
- grade는 668명이 병리 전문의 판독(Thennavan 2021), 24명이 합성이다

### 한계

원자료에 없는 정보 때문에 생긴 것이다. 절차의 잘못이 아니지만 결과를 볼 때 함께 적는다.

- **문서 날짜는 고정 간격이다.** TCGA에는 원발 수술 날짜가 없어 수술 = 진단 + 21일, 병리 보고 = 수술 + 6일(진단 + 27일)로 둔다 (D-02). 실제 첫 투약이 이 병리 보고일보다 빠른 37명은 순서를 만들 수 없어 뺐다 (S-10). 고정값을 바꾸면 제외 인원도 바뀐다
- **"새 약을 정한 날" 대신 실제 투약 시작일을 쓴다.** 원자료에 처방 결정일이 없어서다. 실제 결정일과 시작일 사이에는 차이가 있을 수 있다
- **차트 양식은 실제 병원 양식이 아니다.** 병리 보고서의 항목 구성과 순서는 대한병리학회 유방병리연구회 표준 보고서(JPTM 2021, CC BY-NC)를 참고했고 문장은 옮기지 않았다. CAP 프로토콜은 항목 이름만 봤다. 경과기록·초음파 보고서와 문장 틀은 입력 모듈 가상 차트 틀(`src/input/script/virtual/virtual_chart.py`, 표기 목록 `phrases.csv`·`field_vocab.csv`)을 그대로 쓴다
- **입력 모듈 정확도는 이 형식 안의 값이다.** 표현·약어·오타·순서가 다른 차트에서는 따로 시험해야 한다. 날짜 형식만 바꾼 표현 변형 15건은 있다 (`tests/fixtures/virtual_charts/variants/`)
- **실제 처방은 2000년대 미국 처방이다.** 정답이 아니라 참고용이다 (`truth.csv`)

### 팀이 정한 것과 이유

| 결정 | 이유 |
|---|---|
| Synthea 단독 대신 실제 슬라이드·라벨을 뼈대로 빈칸만 합성 (11-09) | Synthea는 이미지가 없고, 처방에 필요한 칸이 모자라고, 한국 형식이 아니다 |
| pM이 MX인데 병기군이 I~III기면 M0 (D-06, 11-10) | AJCC 병기군 I~III은 원격 전이가 없다는 뜻이다. MX는 평가 안 함일 뿐이다 |
| HER2 원자료가 서로 맞지 않으면 제외 (S-07, 11-10) | 판정과 점수·FISH 중 어느 쪽이 맞는지 알 수 없어서 지어내지 않는다 |
| 결정 시점마다 차트, 그날부터의 값은 `truth.csv`에만 (11-17) | 나중에 안 정보(이후 판정된 PD 등)가 차트에 들어가면 미래를 보고 판단하는 셈이 된다 (시간 누출) |
| grade를 합성 대신 병리 전문의 판독으로 (M-05, 11-18) | 실제 값 먼저. 판독 점수가 있는 환자는 실제 값을 쓸 수 있다 |
| 진단 시 IV기는 빼지 않고 ③ 갈래로 (S-03, 12-01) | 고식 치료 결정 장면도 처방 모듈 시험에 필요하다 |

결정 전체와 날짜는 [notes/progress.md](notes/progress.md) "사용자가 정한 것".

### 공개 전에 확인할 것

- grade 값(668명)과 세 판독 점수는 Thennavan 2021 Data S2(CC BY-NC-ND 4.0)에서 계산한 값이다. 원본 파일은 넣지 않지만, 이 파생값이 `tcga/charts/*/chart.txt`와 `tcga/fields.csv`에 들어 있다. "ND(변경 금지)" 조건에서 파생값을 공개 저장소에 둬도 되는지 아직 확인하지 않았다. 애매하면 grade 칸만 `local/`로 옮기고 공개본에는 받아서 계산하는 코드(`scripts/fetch_thennavan.py`)만 둔다

## 폴더 구조

```
src/virtual_hospital/                 ← git: 코드와 문서
├── README.md                         이 문서
├── db_schema.sql                     가상 병원 DB 표 정의 (scripts/db.py가 읽음)
├── scripts/                          코드 전부 (python -m src.virtual_hospital.scripts.<이름>)
│   ├── common.py                     경로, 규칙 표 읽기, vp 번호로 정한 난수
│   ├── tcga_convert.py · tcga.py     TCGA → patient_state, 고르기·옮기기·계산·합성
│   ├── render.py · gates.py · verify.py   chart.txt, 관문 G, 검증 V
│   ├── build.py · tcga_recur.py · bcnb.py · confirmed.py   만들기 (아래 "만드는 순서")
│   ├── fetch_hgvsc.py · fetch_thennavan.py                 자료 받기
│   ├── bcnb_check.py · mini_probe.py · llm_run.py          점검·시험
│   ├── embed_slides.py               타일 벡터 .h5 → 슬라이드 벡터 .npz (GPU 서버에서, numpy·h5py만)
│   └── db.py                         DB 만들기 + 읽기 함수
└── notes/                            설계·기준·기록 (아래 "문서")

data/virtual_hospital/
├── rules/                            ← git: rules.csv(규칙 원본), references.csv(문헌 값),
│                                        thresholds.csv, phrases.csv, image_tables.csv
├── source/                           ← git: TCGA 크롭본·병합본 CSV (tcga_convert.py 입력)
├── tcga_hgvsc.csv                    ← git: 변이 c. 표기 (fetch_hgvsc가 만듦)
├── tcga/, tcga_recur/                ← git: patients·fields·truth(·treatments).csv, NOTICE.md,
│   │                                    images/(이미지 표 틀), charts/<VH-T…>/
│   └── charts/<VH-T…>/chart.txt, expected/{patient_state, biomarker_record, confirmed_state}.json
├── reports/                          ← git: 생성 보고, 뺀 환자, 관문 결과, confirmed.md
└── local/                            ← git 제외 (예외: 아래 ★ 표시 = TCGA 공개 자료만, git에 있음)
    ├── bcnb_raw/                     BCNB 원자료 37GB (각자 받음: WSIs/, patient-clinical-data.xlsx)
    ├── bcnb/                         BCNB 차트·정답·이미지 표 (각자 만듦, tcga/와 같은 구성)
    ├── reports/                      BCNB 보고, 처방 흐름 시험 결과 (vh_flow_runs_2026-11-18/)
    ├── source_map.csv · slide_map.csv   ★ 가상 번호 ↔ TCGA 원본 ID·슬라이드 (TCGA만)
    ├── mutations.tsv                 ★ cBioPortal 변이 (fetch_hgvsc 입력)
    ├── thennavan2021/                등급 판독 원본 (CC BY-NC-ND, fetch_thennavan이 받음)
    ├── llm_runs/                     입력 모듈 LLM 시험 결과
    ├── features/                     슬라이드 벡터 tcga_hoptimus0.npz(★) · bcnb_hoptimus0.npz
    │   └── <묶음>/<파일>.h5          타일 벡터 (보통 GPU 서버에만, 필요할 때 받음)
    └── virtual_hospital.db           각자 만드는 DB 한 파일 (약 56MB)

tests/virtual_hospital/               ← git
├── test_virtual_hospital.py          규칙 id ↔ 표, 다시 만들면 같은지, BCNB가 local/에만 있는지
└── test_db.py                        DB (BCNB·벡터가 없으면 그 검사만 건너뜀)
```

`.gitignore`: `data/` 안은 원래 csv·txt·py만 올리지만, `data/virtual_hospital/` 아래는 json·md도 올리고 `local/`은 뺀다. 단 TCGA 공개 자료만 담은 `local/source_map.csv`·`slide_map.csv`·`mutations.tsv`·`features/tcga_hoptimus0.npz`는 올린다 (다른 컴퓨터에서 원본 ID 대응·유사 환자 검색에 필요).

## 만드는 순서

`team_project` 폴더에서 `team_project` 환경으로 실행한다. 같은 상위 폴더에 `team_project_final`(모듈 1: MKI67 발현, 슬라이드 QC·썸네일)이 있어야 한다.

| 단계 | 명령 | 읽는 것 | 만드는 것 | 언제 |
|---|---|---|---|---|
| 0 | `python -m src.virtual_hospital.scripts.fetch_thennavan` | Europe PMC | `local/thennavan2021/mmc3.xlsx` | 처음 한 번 (1단계의 grade 판독 점수) |
| 1 | `python -m src.virtual_hospital.scripts.build` | `source/`, `tcga_hgvsc.csv`, `local/thennavan2021/`, `team_project_final` | `tcga/`, `reports/`, `local/source_map.csv`·`slide_map.csv` | 규칙·코드를 바꿀 때마다 |
| (1-1) | `python -m src.virtual_hospital.scripts.fetch_hgvsc` | `local/source_map.csv`, `local/mutations.tsv`, GDC·Genome Nexus | `tcga_hgvsc.csv` | 변이 표기가 없을 때만 (git에 있음). 받은 뒤 1단계를 다시 |
| 2 | `python -m src.virtual_hospital.scripts.tcga_recur` | 1단계와 같은 원본 (TCGA ①을 다시 계산해 씀) | `tcga_recur/` | 1단계 뒤 |
| 3 | `python -m src.virtual_hospital.scripts.bcnb` | `local/bcnb_raw/`, `source/`(Allred·폐경 분포) | `local/bcnb/`, `local/reports/` | BCNB 원자료를 받은 사람만 |
| 4 | `python -m src.virtual_hospital.scripts.confirmed` | 1~3단계의 `charts/*/expected/` | 차트마다 `expected/confirmed_state.json`, `reports/confirmed.md` | **마지막에** (1·2단계가 차트 폴더를 새로 만들어서) |
| 4-1 | `python -m src.virtual_hospital.scripts.esmo_answer` (`--check`) | `tcga/charts/*/expected/confirmed_state.json`, `rules/esmo_path_rules.csv`, C의 ESMO 청크 파일 | TCGA ① 차트마다 `expected/guideline.json` (ESMO 경로 답지, C 형식, C 검수 전 `draft`; 경로를 정할 수 없는 환자는 `unresolved`), `reports/esmo_answer_summary.csv`, 검수표 `reports/esmo_answer_review.csv` (규칙마다 최대 5명; C가 적은 검수 칸은 정답 청크가 같으면 다시 만들어도 남는다) | 4단계 뒤 (1단계가 차트 폴더를 새로 만들어서). 추천·검색 코드를 불러 쓰지 않는다 |
| 5 | `python -m pytest tests/virtual_hospital` | 위 결과 | — | 만들 때마다 |
| 6 | `python scripts/embed_slides.py <h5 폴더> <출력.npz>` (GPU 서버에 파일만 복사해 실행) | 타일 벡터 `.h5` (GPU 서버의 `tcga_all/features`, `bcnb-ln-module2/outputs/features_hoptimus0`) | `local/features/<묶음>_hoptimus0.npz` | 타일 벡터가 바뀔 때. 저장소 없이 파일 하나만 서버에 복사해 돌림 |
| 7 | `python -m src.virtual_hospital.scripts.db build` | 1~4단계 결과, `local/features/` | `local/virtual_hospital.db` | 1~6단계 뒤. 매번 새로 만듦. 확인: `python -m src.virtual_hospital.scripts.db info` |

점검·시험 (필요할 때):

- `python -m src.virtual_hospital.scripts.bcnb_check data/virtual_hospital/local/bcnb_raw`: BCNB 원자료 점검 (개수·ID만)
- `python -m src.virtual_hospital.scripts.mini_probe`: 정답을 B `assess`와 화면 1 초안에 넣어 `unknown`·빈 칸을 셈
- `python -m src.virtual_hospital.scripts.llm_run`: 차트를 입력 모듈 LLM으로 끝까지 돌리고 채점 (GPU 터널 필요)
- 처방 흐름 전체(C 검색 → B 추천 → D 급여)는 `src.app.script.run_flow`로 돈다. 가상 병원 차트로 돌린 방법은 [notes/progress.md](notes/progress.md) §3

## 가상 병원 DB

`local/virtual_hospital.db` (SQLite, git 제외). BCNB 값이 들어 있어 각자 7단계로 만든다.

| 들어 있는 것 (2026-11-19) | 수 |
|---|---|
| 환자 (장면) | 1,651: tcga_postop 671, tcga_recur 9, bcnb_preop 971 |
| 차트, 문서, 정답 JSON (patient_state·biomarker_record·confirmed_state) | 1,651, 4,946, 4,953 |
| fields, truth, treatments | 35,201, 13,324, 28 |
| 슬라이드, BCNB 주석 | 1,691, 971 |
| 슬라이드 벡터 (H-optimus-0, 종양 타일 평균, 없으면 전체 평균) | 1,634: TCGA 663, BCNB 971 |

읽기 함수 (`src.virtual_hospital.scripts.db`):

```python
from src.virtual_hospital.scripts import db
con = db.connect()
# 병원 쪽 (EMR 흉내): 실제 병원 DB에 있는 것만 (식별 정보, 문서)
db.find_patients(con, "10000043")                          # 등록번호·가상 번호·이름 → 외래 날(장면)마다 한 줄
db.request_chart(con, "10000043", as_of="2028-08-28")      # 그날까지 마지막 외래의 문서 (종류·날짜·본문) + chart_text
# 정답 쪽 (채점, 정답 방식 시험)
db.list_patients(con, branch="bcnb_preop", subtype=...)   # 환자 목록 (아형 등 정답 요약 칸 포함)
db.get_chart(con, vp_id)                                   # chart.txt
db.get_state(con, vp_id, kind="confirmed_state", allow_answer=True)   # patient_state / biomarker_record / confirmed_state
db.slides(con, vp_id); db.slide_file(con, slide_id)        # 슬라이드 목록, 원본 파일 위치
db.similar(con, slide_id, k=10)                            # 같은 묶음 안 cosine 유사 슬라이드 (같은 환자 제외)
db.tile_features(con, slide_id, feature_set)               # 타일 벡터 (local/features/<묶음>/에 .h5가 있을 때, h5py 필요)
db.truth(con, vp_id, allow_future=True)                    # 판정 기준일 뒤의 값: allow_future를 줘야만 읽힘
```

- 병원 쪽과 정답 쪽: 실제 병원 DB에는 식별 정보와 문서만 있고 `patient_state` 같은 정답은 없다. 처방 모듈이 병원에 차트를 요청하는 그림은 `request_chart()`로 재현한다 (받은 `chart_text`를 입력 모듈 `pipeline.run`에 넣는다). 정답 JSON은 `allow_answer=True`, 미래 값은 `allow_future=True`를 줘야 읽힌다. `documents` 표는 장면 차트를 입력 모듈 `split()`으로 나눈 문서이고, 이어 붙이면 `chart.txt`와 같다
- 열쇠는 `(vp_id, branch)`. 같은 TCGA 환자가 수술 후·재발 두 장면에 있을 수 있다 (예: VH-T0043). `branch`를 안 주면 하나뿐일 때만 찾는다
- 차트 식별줄은 환자 단위다 (규칙 R-08·Y-08). 등록번호 8자리 = TCGA 1·BCNB 2 + 가상 번호 7자리 (VH-T0043 → 10000043), 연락처 010-등록번호 앞 4자리-뒤 4자리, 이름은 환자마다 다른 가상 이름. 같은 환자의 두 장면은 같은 번호·이름이다
- `patient_ref`는 장면 단위다 (규칙 D-12). 재발 장면은 `vp_id` + `-R` (예: VH-T0043-R)이라 화면 1 확정 파일과 추천 저장 폴더가 장면마다 따로 생긴다. `patients` 표에 `registration_no`·`patient_name`·`patient_ref`가 있다
- TCGA와 BCNB 벡터는 타일 크기·배율이 달라 섞어 비교하지 않는다

## 문서

| 문서 | 내용 |
|---|---|
| [notes/progress.md](notes/progress.md) | 2026-11-09 ~ 11-19 한 일, 사용자 결정, 처방 흐름 시험 결과, 남은 것 |
| [notes/design.md](notes/design.md) | 설계: 규칙 체계, 시점과 정답 분리, 칸별 규칙, 결측, CSV·chart.txt, 이미지, 검증·관문 |
| [notes/synthetic_criteria.md](notes/synthetic_criteria.md) | 칸별로 어떻게 합성했는지, 실제 값을 바꾼 것, 문헌 값 |
| [notes/build_guide.md](notes/build_guide.md) | 규칙 문서·코드 안내, 처방 모듈에서 쓰는 파일 |
| [notes/bcnb_check.md](notes/bcnb_check.md) | BCNB 원자료 점검 |
| [notes/mini_findings.md](notes/mini_findings.md) | 처방 모듈 점검 결과 (읽기만) |
| [notes/module_result_format_proposal.md](notes/module_result_format_proposal.md) | 이미지 모듈 결과 형식 제안 (팀 합의 전) |

## 데이터 출처와 인용

이 저장소에는 원본 데이터가 들어 있지 않다. 각 데이터는 아래 출처에서 받아야 하며, 쓸 때는 함께 인용한다.

**TCGA-BRCA**

The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

- Grossman RL, et al. Toward a shared vision for cancer genomic data. N Engl J Med. 2016;375(12):1109-1112. doi:10.1056/NEJMp1607591 (GDC)
- Liu J, et al. An integrated TCGA pan-cancer clinical data resource to drive high-quality survival outcome analytics. Cell. 2018;173(2):400-416.e11. doi:10.1016/j.cell.2018.02.052 (생존 자료)
- Cerami E, et al. The cBio cancer genomics portal: an open platform for exploring multidimensional cancer genomics data. Cancer Discov. 2012;2(5):401-404. doi:10.1158/2159-8290.CD-12-0095
- Gao J, et al. Integrative analysis of complex cancer genomics and clinical profiles using the cBioPortal. Sci Signal. 2013;6(269):pl1. doi:10.1126/scisignal.2004088

**BCNB**

- Xu F, Zhu C, Tang W, et al. Predicting axillary lymph node metastasis in early breast cancer using deep learning on primary tumor biopsy slides. Front Oncol. 2021;11:759007. doi:10.3389/fonc.2021.759007 · https://bupt-ai-cz.github.io/BCNB/
- BCNB 약관(원본·수정본 재배포 금지)에 따라 이 저장소에는 BCNB 원본과 BCNB로 만든 가상환자 기록·차트·정답·주석을 넣지 않는다 (`data/virtual_hospital/local/`은 git 제외). BCNB를 쓰는 코드는 비상업 연구 목적에 한한다.

**조직학적 등급 (TCGA, 병리 전문의 판독)**

- Thennavan A, Beca F, Xia Y, et al. Molecular analysis of TCGA breast cancer histologic types. Cell Genomics. 2021;1(3):100067. doi:10.1016/j.xgen.2021.100067 · Data S2 (`mmc3.xlsx`, 조직 소견 11가지 점수)
- Heng YJ, et al. The molecular basis of breast cancer pathological phenotypes. J Pathol. 2017;241(3):375-391. PMID 27861902 (판독 채점표)
- Data S2는 CC BY-NC-ND 4.0이라 원본은 `data/virtual_hospital/local/thennavan2021/`에만 둔다. 가상환자 차트에는 그 판독 점수로 정한 등급과 세 점수(관 형성·핵 다형성·유사분열)를 쓴다 (규칙 M-05, 668명). 판독이 없는 24명은 합성(Y-05). 자세한 출처와 표시: [data/virtual_hospital/tcga/NOTICE.md](../../data/virtual_hospital/tcga/NOTICE.md)

**변이 주석**

- de Bruijn I, et al. Genome Nexus: a comprehensive resource for the annotation and interpretation of genomic variants in cancer. JCO Clin Cancer Inform. 2022;6:e2100144. doi:10.1200/CCI.21.00144

**합성 값의 문헌 근거** (Ki-67, 판독 점수 없는 환자의 grade, ECOG, 겨드랑이 초음파): 숫자와 출처, 표 번호는 [rules/references.csv](../../data/virtual_hospital/rules/references.csv)

## 주의

- 연구·교육용 가상 데이터다. 진단·처방에 쓰지 않는다
- 차트의 이름·등록번호·주민번호·연락처는 모두 가짜다. 이름은 통계청 2015 인구주택총조사 상위 10개 성씨 비율과 정해 둔 글자 조합으로 만든 것이라 실제 인물이 아니다 (`rules/names.csv`)
- 차트 글은 로컬 모델에서만 처리한다 (외부 API 금지)

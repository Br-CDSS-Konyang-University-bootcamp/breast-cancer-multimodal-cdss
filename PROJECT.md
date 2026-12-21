# PROJECT.md — 폴더 구조 · 수정 규칙 · 작업 안내

`breast-cancer-multimodal-cdss`는 팀원이 각자 만든 모듈을 **한 화면**에 묶는 통합 리포지토리입니다.
왼쪽 사이드바에서 치료 순서대로 모듈을 고르면 오른쪽 작업 영역에 그 모듈 화면이 열립니다.
실행 방법과 데이터 원칙은 [README.md](README.md)를 보세요.

작성: 2026-12-08

---

## 1. 전체 폴더 구조

```
breast-cancer-multimodal-cdss/
├─ README.md                실행법, 모듈 소개, 환자 정보 칸, 데이터 원칙
├─ PROJECT.md               이 문서: 폴더 구조 · 수정 규칙 · 작업 안내
├─ pyproject.toml           파이썬 버전, pytest 설정 (공통 시험은 tests/만)
├─ requirements.txt         공통 시험용 패키지 (pytest)
├─ .gitignore               runs/, 최상위 data/, 대용량 · 가중치 · 비밀 파일 제외
│
├─ server/                  ① 통합 화면 서버 (파이썬)
│  ├─ app.py                서버: web/ 화면을 보여 주고 /api/로 환자 · 모듈 · 결과를 줌
│  ├─ registry.py           사이드바 순서(ORDER), 모듈 불러오기 · 실행 조건 · 실행 · 결과 저장
│  └─ patients.py           환자 명단 (가상 병원 차트 전부: TCGA · TCGA 재발 · 로컬 BCNB)
│
├─ modules/                 ② 모듈별 파이썬 코드 (모듈마다 폴더 하나)
│  ├─ README.md             모듈과 서버의 약속 (module.py), subtree pull 명령
│  ├─ lymph_node/           림프절 전이 예측 (A) ← module2_ln/은 모듈 2 리포지토리 그대로 (subtree)
│  ├─ recurrence/           원격 재발 위험 예측 (C) ← 모듈 1 리포지토리 그대로 (subtree)
│  ├─ similar_cases/        병리적 유사 환자 조회 (D)
│  ├─ prescription/         처방 추천 (공동) ← team_project_mini 리포지토리 그대로 (subtree)
│  └─ report/               통합 리포트 (D)
│
├─ web/                     ③ 화면 작업공간 (HTML · CSS · JS)
│  ├─ README.md             화면 규칙 (공용 디자인, 모듈 화면 세 가지 약속)
│  ├─ index.html            화면 껍데기 (사이드바 · 환자 바 · 작업 영역)
│  ├─ shared/               공용 디자인 · 도구 (tokens.css, base.css, ui.js, api.js, shell.js)
│  └─ modules/<id>/         모듈별 화면 (panel.html · panel.css · panel.js)
│
├─ tests/                   ④ 공통 시험 (모듈 약속 · 화면 파일 규칙 · 서버 API)
└─ runs/                    실행 결과 runs/<환자>/<모듈>.json (git 제외, 서버가 만듦)
```

---

## 2. 폴더마다 하는 일

### ① `server/` — 통합 화면 서버

| 파일 | 하는 일 | 이런 때 고칩니다 |
|---|---|---|
| `app.py` | `python -m server.app`로 켜는 서버. `web/` 파일과 `/api/` 주소를 연다 | API 주소를 새로 만들 때 |
| `registry.py` | 사이드바 순서 `ORDER`, 모듈의 `check()` · `run()` 호출, 결과를 `runs/`에 저장 | 모듈을 추가 · 삭제하거나 순서를 바꿀 때 |
| `patients.py` | 가상 병원 차트(`modules/prescription/data/virtual_hospital/`)를 읽어 환자 명단 · 환자 한 명 찾기 | 환자 칸이나 출처를 바꿀 때 |

### ② `modules/<id>/` — 모듈별 파이썬 코드

모든 모듈 폴더에는 서버와 이어 주는 **`module.py`** 가 있습니다 (`MODULE` · `check()` · `run()`, 약속은 [modules/README.md](modules/README.md)).

| 폴더 | 사이드바 | 담당 | 하는 일 | 지금 상태 |
|---|---|---|---|---|
| `lymph_node/` | 1 림프절 전이 예측 | A | 생검 H&E → 수술 후 림프절 전이 확률 · 판정 (저위험 / 전이 의심) + 조각별 기여 지도. 전이 개수(1–2개 vs 3개 이상)는 구분하지 못해 제공하지 않음. GenBio-PathFM + gated ABMIL, BCNB 학습, TCGA 외부 검증. 코드는 `module2_ln/` | **연결됨.** 모델을 다시 돌리지 않고 GPU 서버에서 미리 만든 결과 JSON · 그림을 읽어 보여 줌 (결과 폴더는 아래 3-5) |
| `recurrence/` | 2 원격 재발 위험 예측 | C | H&E로 읽히는 재발 유전자 → 10년 원격 재발 위험 (Oncotype 검사 권고 근거). TCGA · METABRIC · SCAN-B. 코드는 `module1_recurrence/`, 문서는 `docs/` | 코드는 옮김(subtree). `module.py`는 자리 표시, C가 `run()` 연결 |
| `similar_cases/` | 3 병리적 유사 환자 조회 | D | 절제 H&E + 임상 → 비슷한 과거 환자 k명의 치료 · 경과 (4-B 파트 2, TCGA) | **연결됨.** 4-B 검색 코드와 검색 DB(`db/hoptimus_v7/`, TCGA 673명)가 들어 있어 받자마자 실행됨. 처방 모듈의 확정 파일이 있으면 그 값으로, 없으면 환자 정보 칸으로 검색. 사진은 환자 칸 `slide_h5`가 있으면 그 사진으로, 없으면 가상 병원 환자의 원래 TCGA 슬라이드 특징(대응표로 찾은 검색 DB 저장값)으로 비교하고, 둘 다 없으면 임상 조건 + 나이로 순위 |
| `prescription/` | 4 처방 추천 (mini) | 공동 | mini 전체: 입력 → 바이오마커 → 확정 → 지침 검색(RAG) · LLM 추천 · 급여 판정, 가상 병원 | **연결됨.** 패널 안에 mini 화면 1(처방 조건 확정) → 화면 2(처방 추천 · 선택)를 그대로 엶. [결과 가져오기]로 최신 확정 · 추천 · 선택을 통합 리포트로 |
| `report/` | R 통합 리포트 | D | 앞 모듈 결과를 모아 환자 한 명의 리포트로 만듦 | 각 모듈 요약만 모음. LLM 리포트 문장은 D가 연결 |

- 선행항암 환자는 원격 재발 · 유사 환자 버튼이 꺼집니다 (두 모듈 모두 치료 전 조직 기준).
- 림프절 전이 예측은 BCNB 가상 환자(생검 단계, `VH-B…`)에게만 켜집니다. TCGA 환자는 이미 수술한 장면이라 꺼집니다.
- 처방 추천은 그 환자의 mini 차트(`<사례>/chart.txt` + `expected/patient_state.json`)가 없으면 꺼집니다.
- 가상 병원 데이터는 처방 모듈 안(`modules/prescription/src/virtual_hospital/`, `data/virtual_hospital/`)에 그대로 있습니다.

### ③ `web/` — 화면 작업공간

| 위치 | 하는 일 |
|---|---|
| `index.html` | 화면 껍데기: 사이드바 · 환자 바 · 작업 영역 |
| `shared/tokens.css` | 공용 디자인 값: 색 · 글꼴 · 글자 크기 · 간격 · 모서리 |
| `shared/base.css` | 껍데기 배치(`shell-`)와 공용 부품(`ui-`: 카드 · 버튼 · 배지 · 표 · 알림) |
| `shared/ui.js` · `api.js` · `shell.js` | 공용 화면 도구, 서버 호출, 환자 고르기 · 사이드바 · 모듈 화면 열기 |
| `modules/<id>/` | 모듈 화면: `panel.html`(배치) · `panel.css`(스타일) · `panel.js`(기능) |

화면 규칙은 [web/README.md](web/README.md)에 있습니다.

### ④ `tests/` — 공통 시험

`python -m pytest`로 돕니다. 확인하는 것은 아래 세 가지입니다.
- 모든 모듈이 `module.py` 약속을 지키는지
- 화면 파일이 규칙(조각 HTML, CSS 범위, `mount`)을 지키는지
- 서버 API가 동작하는지

모듈 자체 시험은 그 모듈 폴더에서 돌립니다 (예: `cd modules/prescription; python -m pytest`).

---

## 3. 수정 규칙

### 3-1. 누가 어디를 고치나

| 구분 | 위치 | 규칙 |
|---|---|---|
| **공용** | `server/`, `web/index.html`, `web/shared/`, `tests/`, `README.md`, `PROJECT.md`, `pyproject.toml`, `.gitignore` | 모든 화면 · 모듈에 영향이 있습니다. **PR에 다른 담당자 1명 이상을 리뷰어로** 넣고 합의 뒤 머지합니다 |
| **모듈 담당** | `modules/<id>/`, `web/modules/<id>/` | 담당자가 자유롭게 고칩니다. 다른 사람의 모듈 폴더는 고치지 않습니다 (고칠 일이 있으면 담당자에게 요청) |
| **subtree 폴더** | `modules/prescription/`, `modules/recurrence/` (각 `module.py` 제외), `modules/lymph_node/module2_ln/` | **여기서 직접 고치지 않습니다.** 원래 리포지토리에서 고치고 subtree pull로만 가져옵니다 (3-3) |

### 3-2. 작업 순서

1. `main`에서 브랜치를 만듭니다. 이름은 `<모듈>/<내용>`으로 짓습니다 (예: `lymph_node/heatmap`, `web/shared-badge`).
2. 고친 뒤 `python -m pytest`가 통과하는지 확인합니다. 화면을 고쳤으면 `python -m server.app`로 직접 눌러 봅니다.
3. PR을 올리고, 리뷰를 받은 뒤 머지합니다. `main`에 직접 push하지 않습니다.

### 3-3. ⚠️ 처방 모듈(mini) · 모듈 1은 한 번씩 subtree pull 해 주세요

`modules/prescription/`과 `modules/recurrence/`는 원래 리포지토리를 **복사해 넣은 것**입니다 (git subtree, 2026-12-08).
두 리포지토리는 **자동으로 맞춰지지 않습니다.** 원래 리포지토리에서 머지한 변경은 누군가 pull해 줘야 들어옵니다.

- **처방 추천은 mini에서 계속 작업합니다 (2026-12-08 결정).** 팀원은 지금처럼 mini 리포지토리에서 PR로 작업합니다.
- **언제 pull하나:** mini에 PR이 머지될 때마다 하는 게 가장 좋고, 늦어도 **매주 한 번**, 그리고 **발표 · 시연 전에는 꼭** 합니다.
- **하는 법:** 이 리포지토리 최상위에서 브랜치를 만들고 아래 명령을 실행한 뒤 PR로 올립니다.

```powershell
git switch -c sync/mini
```

```powershell
git subtree pull --prefix=modules/prescription https://github.com/Br-CDSS-Konyang-University-bootcamp/prescription_model_breast_cancer.git main -m "처방 추천: mini main 반영"
```

모듈 1도 원래 리포지토리에서 작업한다면 같은 방법으로 가져옵니다.

```powershell
git subtree pull --prefix=modules/recurrence https://github.com/seonjinj0616-cyber/Recur_prediction_model-breast-cancer-.git main -m "원격 재발 위험: 모듈 1 main 반영"
```

모듈 2(림프절 전이 예측) 코드도 원래 리포지토리에서 작업하므로 같은 방법으로 가져옵니다 (`module.py` · `tests/`는 `module2_ln/` 밖이라 충돌하지 않음).

```powershell
git subtree pull --prefix=modules/lymph_node/module2_ln https://github.com/seungminyum/bcnb-ln-module2.git main --squash -m "림프절 전이 예측: 모듈 2 main 반영"
```

- **pull한 뒤 확인:** `python -m pytest`(공통 시험)를 돌리고, 화면에서 처방 추천을 한 번 실행해 봅니다.
  mini 쪽 함수 이름이나 결과 모양이 바뀌면 `modules/prescription/module.py`도 함께 고칩니다.
- **충돌을 막으려면:** subtree 폴더 안을 이 리포지토리에서 직접 고치지 않습니다. 예외는 `module.py`입니다. 원래 리포지토리에 없는 파일이라 충돌하지 않습니다.

### 3-4. 데이터 · 비밀

- 원본 WSI, `.h5` · `.db` · `.npz` · 모델 가중치, 최상위 `data/`, `runs/`는 올리지 않습니다 (`.gitignore`).
  - 예외: 유사 환자 검색 DB `modules/similar_cases/db/hoptimus_v7/` (8MB). TCGA-BRCA 공개(open-access) 환자 673명의 사진 벡터(H-optimus-0, Apache-2.0)와 임상표만 들어 있고, BCNB · METABRIC 값은 없습니다. 받자마자 돌아가도록 팀 동의를 받아 올립니다.
  - 예외: 원격 재발 위험 시작용 DB `modules/recurrence/db/recurrence.db` (2.4MB). TCGA 가상 환자 423명의 교차검증 결과(재발 점수 · 유전자 272개), TCGA로 학습한 H&E 모델, 확률 고정값만 들어 있습니다. 가상 환자 ↔ TCGA 대응(슬라이드 ID) · 슬라이드 벡터 · 그림은 뺐습니다 (`c2_report_db seed`). 화면은 처음 켤 때 이 파일을 `modules/recurrence/local/`(git 제외)로 복사해 쓰므로 git의 파일은 바뀌지 않습니다.
- **BCNB**는 원본 · 패치 · 라벨 · feature를 올리지 않습니다 (재배포 금지). BCNB로 학습한 모델은 비상업 전용입니다.
- 지침 PDF 원문, 심평원 공고 원문과 거기서 만든 파일은 올리지 않습니다 (mini 규칙 그대로).
- API 키 · 비밀번호는 `.env`에만 둡니다.
- 이 리포지토리는 **공개**입니다. 환자 차트 원문이나 실제 환자 정보는 절대 올리지 않습니다.

### 3-5. 로컬에만 있는 파일 (각자 준비)

git에는 없지만 실행에 필요한 파일입니다. 원래 폴더에서 복사하거나 다시 만듭니다.

| 모듈 | 필요한 파일 | 위치 |
|---|---|---|
| 처방 추천 | 지침 · 급여 검색 색인, 급여 청크 · `index_status.json` | `modules/prescription/data/qdrant_db/`, `modules/prescription/data/reimbursement/` |
| 처방 추천 | LLM (qwen3:14b) | GPU 서버 SSH 터널 주소를 환경 변수 `CDSS_LLM_HOST`에 넣음 (예: `http://127.0.0.1:11435`). 없으면 이 PC의 Ollama |
| 처방 추천 | 파이썬 패키지 (`qdrant-client`, `sentence-transformers`, `jsonschema` 등) | 서버를 mini와 같은 conda 환경 `team_project`에서 켬 (아래) |
| 처방 추천 | mini가 저장하는 확정 · 추천 · 의사 선택 (자동으로 생김) | `modules/prescription/data/input/confirmed/`, `data/app/recommendations/`, `data/app/decisions/` |
| 가상 병원 BCNB | BCNB 원자료 · 차트 | `modules/prescription/data/virtual_hospital/local/` |
| 림프절 전이 예측 | 미리 만든 결과 JSON · 기여 지도 · 조각 · 핵 윤곽 그림 (GPU 서버 모듈 2 `outputs/`의 `results_json/` · `contribution/` · `cells/`) | `modules/lymph_node/local/outputs/` 또는 환경 변수 `LN_RESULTS_DIR` (git 제외, BCNB 재배포 금지) |
| 림프절 전이 예측 | 환자 ID → BCNB 번호 연결표 | BCNB 가상 환자는 가상 병원 연결표 `modules/prescription/data/virtual_hospital/local/bcnb/source_map.csv`를 자동으로 읽음 (BCNB 가상 환자를 만들면 생김). 따로 이을 때만 `modules/lymph_node/local/patient_map.csv` (`patient_id,bcnb_id`) |
| 원격 재발 위험 | 발현 행렬 · 슬라이드 feature | `modules/recurrence/data/` (받는 법은 `module1_recurrence/data/scripts/`) |

처방 추천까지 쓰려면 GPU 서버 터널을 연 창을 둔 채로 서버를 이렇게 켭니다.

```powershell
conda activate team_project; $env:CDSS_LLM_HOST = "http://127.0.0.1:11435"; python -m server.app
```

처방 추천을 처음 열면 통합 서버가 mini 화면 서버(`http://127.0.0.1:8511`, 포트는 `CDSS_MINI_PORT`)를 같은 환경으로 띄웁니다.
mini 개발용 화면 서버(8501)와는 따로 돕니다.

(2026-12-08 확인: VC-0101을 패널 안 mini 화면 1에서 확정 → 화면 2에서 GPU 서버 qwen3:14b로 추천 약 1분, 후보 2안이 mini 결과와 같음)

---

## 4. 모듈을 새로 붙일 때

1. 코드를 `modules/<id>/`에 넣고 `module.py`(`MODULE` · `check()` · `run()`)를 만듭니다.
2. 화면을 `web/modules/<id>/`에 만듭니다 (`panel.html` · `panel.css` · `panel.js`).
3. `server/registry.py`의 `ORDER`에 id를 넣습니다 (공용 파일이라 리뷰 필요).
4. `python -m pytest`가 통과하면 PR을 올립니다.

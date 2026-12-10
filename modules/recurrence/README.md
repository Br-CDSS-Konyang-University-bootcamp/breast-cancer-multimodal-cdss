# 2 원격 재발 위험 예측 (모듈 1, 담당 C)

수술 H&E → H&E로 읽히는 재발 유전자(272개) → 10년 원격 재발 확률 (저 < 5% / 중 5–10% / 고 ≥ 10%) + 유전자 설명.
Oncotype 검사 전 선별용 연구 추정치입니다 (Oncotype 결과가 아니며 항암 이득은 판단하지 않습니다).
선행항암을 받지 않은 HR+/HER2− 환자만 실행됩니다.

## 통합 화면에서 쓰기

1. **DB는 레포에 들어 있습니다** (`db/recurrence.db`, 2.4MB). 따로 받을 것은 없습니다.
2. **파이썬 패키지 설치 (새 컴퓨터에서 처음 한 번)**: 리포지토리 최상위에서
   ```powershell
   python -m pip install numpy pandas matplotlib scikit-learn joblib lifelines
   ```
   conda 환경(`team_project`)이면 `conda install -n team_project -c conda-forge numpy pandas matplotlib scikit-learn joblib lifelines`.
3. 리포지토리 최상위에서 서버를 켭니다: `python -m server.app` → http://127.0.0.1:8000
4. TCGA 가상 환자(VH-T…)를 고르고 사이드바 "원격 재발 위험 예측"을 엽니다. 결과와 그림이 바로 보입니다 (그림은 환자마다 처음 열 때 몇 초 걸려 그립니다).

## DB 두 개

| 파일 | git | 하는 일 |
|---|---|---|
| `db/recurrence.db` (시작용) | 올림 | TCGA 가상 환자 423명의 교차검증 결과 · 모델 · 확률 고정값. 화면은 이 파일에 쓰지 않습니다 |
| `local/recurrence.db` (작업용) | 안 올림 | 처음 켤 때 시작용을 복사해 만듭니다. 그림 캐시와 이 컴퓨터에서 분석한 새 환자가 여기에 쌓입니다 |

- 각 컴퓨터에서 바뀌는 것은 `local/`뿐이라 git에 올라가거나 충돌하지 않습니다. 대신 새 환자 결과는 그 컴퓨터에만 있습니다.
- 시작용 DB가 새로 올라오면 `local/recurrence.db`를 지우고 화면을 다시 엽니다 (그 컴퓨터에서 넣은 새 환자도 같이 지워짐).
- 다른 DB를 쓰려면 환경 변수 `RECUR_DB`에 경로를 넣습니다.
- 시작용 DB에는 가상 환자 ↔ TCGA 대응(슬라이드 ID)이 없습니다. 그래서 화면의 "슬라이드" 칸은 "—"입니다.

## 새 환자 H&E 분석 (선택)

DB에 없는 환자는 화면에서 수술 H&E 슬라이드를 올리거나 서버 컴퓨터 기준 경로를 넣고 "H&E 분석 시작"을 누르면 특징을 뽑아 결과를 계산합니다
(GPU 약 5분, GPU 없이 CPU로는 약 1~7시간). 이 단계만 아래가 더 필요합니다. 없으면 화면이 무엇이 없는지 알려 줍니다.

1. 패키지
   ```powershell
   python -m pip install h5py openslide-python openslide-bin timm torch huggingface_hub
   ```
   GPU를 쓰려면 torch는 https://pytorch.org 에서 CUDA 버전에 맞는 명령으로 설치합니다.
2. H-optimus-0 가중치 (처음 한 번): Hugging Face에서 `bioptimus/H-optimus-0` 이용 동의 → `hf auth login` → 화면에서 처음 분석할 때 받아 둡니다.

## 시작용 DB 다시 만들기 (담당자)

결과 · 모델을 바꿨을 때만. 원래 DB(대응표 포함, 만드는 법은 `module1_recurrence/models/scripts/c2_report_db.py` 맨 위)에서,
모듈 1 리포지토리 최상위에서 실행합니다.

```powershell
python -m module1_recurrence.models.scripts.c2_report_db seed --db <원래 DB> --out <이 리포지토리>/modules/recurrence/db/recurrence.db
```

## 시험

```powershell
python -m pytest modules/recurrence/tests
```

# modules/ — 모듈별 파이썬 코드

모듈마다 폴더 하나. 담당자는 **자기 폴더 안만** 고칩니다. 화면은 `web/modules/<id>/`에 따로 있습니다 ([web/README.md](../web/README.md)).

| 순서 | 폴더 | 사이드바 이름 | 담당 | 원래 코드 |
|---|---|---|---|---|
| 1 | `lymph_node/` | 림프절 전이 예측 | A | 모듈 2 (BCNB) |
| 2 | `recurrence/` | 원격 재발 위험 예측 | C | 모듈 1 (team_project_final) |
| 3 | `similar_cases/` | 병리적 유사 환자 조회 | D | 모듈 4-B 파트 2 (TCGA) |
| 4 | `prescription/` | 처방 추천 (mini) | 공동 | team_project_mini |
| R | `report/` | 통합 리포트 | D | — |

사이드바 순서는 `server/registry.py`의 `ORDER` 한 곳에서 정합니다.

## 약속: `modules/<id>/module.py`

서버는 이 파일 하나만 불러옵니다. 아래 세 가지만 있으면 사이드바에 자동으로 붙습니다.

```python
MODULE = {
    "id": "recurrence",            # 폴더 이름과 같게
    "title": "원격 재발 위험 예측",   # 사이드바 버튼 글자
    "kind": "predict",             # predict | recommend | report (버튼 색)
    "stage": None,                 # 쓰이는 단계, 예: "S3". 정해지면 채움 (None이면 표시 안 함)
    "owner": "C",
}

def check(patient: dict) -> str | None:
    """실행할 수 없으면 이유를 돌려줌 → 버튼이 꺼지고 그 이유가 보임. 실행할 수 있으면 None."""

def run(patient: dict, results: dict) -> dict:
    """결과를 {"summary": str, "data": dict}로 돌려줌.
    results = 그 환자로 앞서 실행한 모듈 결과 {모듈 id: 결과} (처방 · 리포트가 앞 결과를 읽을 때 씀)."""

# 선택: 화면에서 추가 입력을 받는 모듈 (화면이 ctx.run({...})으로 줄 때만 세 번째 인자로 옴)
def run(patient: dict, results: dict, inputs: dict | None = None) -> dict: ...
```

- `patient` 칸은 루트 [README.md](../README.md)의 "환자 정보" 표를 따릅니다.
- 서버가 결과를 `runs/<환자>/<모듈>.json`에 저장합니다. 결과 한 건의 모양은 아래와 같습니다.
  `{"module", "patient_id", "created_at", "summary", "data"}`
- `data` 안의 칸은 모듈이 자유롭게 정합니다. 다른 모듈(처방 · 리포트)이 읽는 칸은 이름을 바꾸기 전에 팀에 알립니다.
- 파일 경로로 불러오기 때문에 모듈 안쪽 패키지 이름이 다른 모듈과 같아도 괜찮습니다 (예: mini의 `src`).
  다만 `module.py`가 자기 폴더를 `sys.path`에 넣는 방식이면, 같은 이름(`src`)을 쓰는 모듈은 하나만 둡니다.
- 큰 데이터 · 가중치 · BCNB에서 나온 파일은 git에 올리지 않습니다 (루트 README "데이터 원칙").

## 원래 리포지토리와 맞추기 (git subtree)

`prescription/`과 `recurrence/`는 원래 리포지토리를 커밋 이력째 넣은 것입니다 (2026-12-08). **자동으로 맞춰지지 않습니다.**
원래 리포지토리에서 머지한 변경을 가져오려면, 이 리포지토리 최상위에서 아래를 실행하고 PR로 올립니다.

```powershell
git subtree pull --prefix=modules/prescription https://github.com/Br-CDSS-Konyang-University-bootcamp/prescription_model_breast_cancer.git main -m "처방 추천: mini main 반영"
```

```powershell
git subtree pull --prefix=modules/recurrence https://github.com/seonjinj0616-cyber/Recur_prediction_model-breast-cancer-.git main -m "원격 재발 위험: 모듈 1 main 반영"
```

- 같은 파일을 양쪽에서 고치면 충돌이 나므로, 한 모듈은 **한 곳에서만** 고칩니다.
- **처방 추천은 mini 리포지토리에서 계속 작업합니다 (2026-12-08 결정).** 이 리포지토리의 `modules/prescription/` 안
  (`module.py` 제외)은 직접 고치지 않고, mini에서 머지한 뒤 위 `subtree pull`로만 가져옵니다.
  `module.py`는 mini에 없는 파일이라 여기서 고쳐도 충돌하지 않습니다.
- git에 없는 로컬 파일(가상 병원 DB, BCNB 원자료, `qdrant_db`, `.h5` 등)은 따라오지 않습니다. 원래 폴더에서 복사하거나 다시 만듭니다.
- 모듈 자체 시험은 그 폴더에서 돌립니다: `cd modules/prescription; python -m pytest`

## 기존 코드를 옮길 때

1. 자기 코드를 `modules/<id>/` 아래로 옮깁니다 (예: `modules/recurrence/module1_recurrence/`).
2. `module.py`의 `run()`이 그 코드를 불러 결과를 만들도록 바꿉니다.
3. `python -m pytest`로 공통 시험(`tests/`)이 통과하는지 확인합니다. 자기 모듈 시험은 `modules/<id>/tests/`에 둡니다.

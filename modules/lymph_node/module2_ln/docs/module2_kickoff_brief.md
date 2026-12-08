# 모듈 2 착수보고 근거 자료 — 수술 전 림프절 전이 예측

작성일: 2026-11-02
용도: 착수보고 발표(모듈 2 담당 파트)의 **방향성 · 내용 가이드라인 · 수치 근거** 정리
관련 문서: `research_datasets_models.md` (v6.2, 5장 · 9장), `유방암 치료 경로 모듈 지도` (2026-10-30)
슬라이드 초안: 「모듈 2 착수보고 · 수술 전 림프절 전이 예측」 (14장) — 이 문서의 각 절에 해당 슬라이드 번호를 적어 둠

---

## 0. 발표의 한 줄 메시지

> **겨드랑이 수술은 점점 줄어드는데, 그만큼 림프절 정보가 비게 된다.
> 모듈 2는 이미 찍어 둔 수술 전 생검 슬라이드로 그 빈칸을 채운다.**

### 발표 흐름 (요청 항목 ↔ 슬라이드)

| # | 발표 항목 | 핵심 질문 | 슬라이드 |
|---|---|---|---|
| 1 | 배경 · 최근 이슈 | 왜 지금 수술 전 림프절 예측이 필요한가? | 2–4 |
| 2 | 시중 모델과 비교 | 이미 있는 방법은 무엇이고, 우리는 어디에 서는가? | 5–7 |
| 3 | 프로젝트 안의 역할 | 치료 경로 어디에서, 무엇을 주고받는가? | 8–9 |
| 4 | 개발 계획 | 어떤 데이터로, 어떻게 만들고 평가하나? | (슬라이드 없음 — 9와 10 사이에 2–3장 추가 권장) |
| 5 | 목표 | 6주 안에 무엇을, 어떤 숫자로 보여줄까? | 10–11 |
| 6 | 연구해볼 거리 | 결과로 답하고 싶은 질문과 예상 리스크는? | 12–13 |
| — | 참고문헌 · Q&A | | 14 |

### 작성 원칙
- **임상적 필요 → 빈자리 → 우리 해법** 순서로 설명한다. 기술(MIL, encoder)은 2 · 4 · 6장에서만 다룬다.
- 성능 숫자보다 **"임상에서 쓸 수 있는 확률"**(외부 검증, calibration, NPV)을 차별점으로 내세운다.
- 모듈 결과는 **표준 검사를 대신하지 않는 연구용 추정치**라는 점을 매번 함께 말한다.
- 목표 수치 중 아직 정하지 않은 값은 `[ ]`로 남기고 착수 회의에서 정한다.

---

## 1. 배경 및 최근 이슈 (슬라이드 2–4)

### 1-1. 림프절 상태가 중요한 이유 (슬라이드 2)

| 근거 | 내용 | 출처 |
|---|---|---|
| 전이 빈도 | 유방암 환자의 30–40%에서 겨드랑이 림프절 전이가 발견됨 | Le Boulc'h et al., *J Clin Med* 2021 (메타분석 서론) |
| 영상의 한계 | 겨드랑이 초음파의 전이 검출 **민감도 51%** (95% CI 43–59%), 특이도 거의 100% — 62개 연구, 10,374명 | Le Boulc'h et al., *J Clin Med* 2021 |
| 영상이 놓치는 경우 | 초음파 위음성 비율이 미세 전이에서 0.96, 3개 이상 전이에서 0.28 → 작은 전이일수록 놓침 | 같은 논문 |
| 정답이 나오는 시점 | 실제 림프절 상태(pN)는 수술 후 병리(S6)에서 확정 → 그 전 결정(S4 추가 검사, S5 수술 범위)은 추정에 의존 | 팀 모듈 지도 |

**발표 포인트:** 림프절은 암세포가 처음 도착하는 "정거장"이라 병기와 치료가 이 값으로 갈린다. 그런데 수술 전에 쓸 수 있는 영상은 전이의 절반 정도만 잡아낸다.

> 참고: 단일 기관 연구(Stachs et al., *SpringerPlus* 2013)에서는 초음파 민감도 47.6%, NPV 77%였다. 위음성과 독립적으로 연관된 요인은 전이 크기뿐이었다. 보조 근거로 쓸 수 있다.

### 1-2. 겨드랑이 수술을 줄이는 흐름 (슬라이드 3)

| 연도 | 연구 · 지침 | 핵심 내용 | 출처 |
|---|---|---|---|
| 2011 | ACOSOG Z0011 | 감시림프절 1–2개 전이 + 부분절제 + 전유방 방사선이면 곽청술 생략 | Giuliano et al., *JAMA* 2011 (일반 지식, 원문 재확인 권장) |
| 2023 | **SOUND** (*JAMA Oncol*) | 2cm 이하, 초음파 음성 1,463명 등록(ITT 1,405명). 5년 원격 무병생존(DDFS) SLNB군 97.7% vs 겨드랑이 수술 생략군 98.0%, 비열등 P=.02. 87.8%가 ER+/HER2- | Gentilini et al., *JAMA Oncol* 2023;9(11):1557–64 |
| 2024 | **INSEMA** (*NEJM*) | cT1–2 cN0, 부분절제 환자. per-protocol 4,858명(생략 962 / SLNB 3,896). 침윤성 무병생존(iDFS) 기준 생략이 비열등. 약 90%가 cT1, 2cm 초과 종양 결과는 신뢰구간이 넓음 | Reimer et al., *NEJM* 2024; ESMO 요약 |
| 2025 | **ASCO 가이드라인 개정** | 폐경 후 50세 이상, 수술 전 겨드랑이 초음파 음성, 1–2등급, 2cm 이하, HR+/HER2-, 유방보존치료 환자에게 **감시림프절 생검을 일상적으로 권하지 않음** | Park et al., *J Clin Oncol* 2025 |

**보조 근거**
- SLNB 후 22%가 수술 직후 상당한 팔 기능 장애를, 13%가 1년 후에도 지속되는 문제를 보고함 (ASCO 가이드라인 인용 연구, Consultant360 요약)
- 같은 흐름에 있는 진행 중 무작위 시험: SOUND, INSEMA, BOOG 2013-08, NAUTILUS (ESMO)

**발표 포인트:** 환자의 합병증을 줄이는 좋은 변화다. 다만 다음 장의 "빈자리"를 만든다.

### 1-3. 새로 생긴 질문: 정보의 공백 (슬라이드 4)

| 근거 | 내용 | 출처 |
|---|---|---|
| 숨은 전이 (시험) | SOUND의 SLNB군 중 **13.7%(97명)가 실제 림프절 양성** | Gentilini et al. 2023 |
| 숨은 전이 (실제 진료) | 독일 3개 대학병원 실제 진료 자료(INSEMA 조건 적용)에서 SLNB로 **14.3%(124명)의 숨은 전이** 발견. 18.8%는 수술 후 종양 특성이 바뀌어 2차 겨드랑이 수술이 필요했을 것 | Real-world analysis of INSEMA, 2025 (makadu 게재 PDF) |
| cT 크기별 차이 | 거대 전이 감시림프절 비율이 cT1N0은 10% 미만, cT2N0은 약 20% | Montero Macías et al., *J Gynecol Obstet Hum Reprod* 2026 |
| 보조요법 결정 | monarchE(abemaciclib) 대상: 림프절 4개 이상, 또는 1–3개 + 고위험 특성. NATALEE(ribociclib)는 림프절 양성과 고위험 림프절 음성까지 포함 → 림프절 정보가 대상 여부를 가름 | *Transl Breast Cancer Res* 리뷰 (2025–26) |
| 반대 근거 (균형) | SOUND · INSEMA · SENOMAC · monarchE · NATALEE 통합 분석: CDK4/6 억제제 대상 여부를 알기 위해서만 SLNB를 하면 5년 iDFS 사건 1건을 막는 데 123명(ribociclib)의 수술이 필요 → 수술을 다시 늘리는 것은 득보다 실이 큼 | Pfob et al., *Lancet Oncol* (ASCO Post 2026년 5월 보도) |
| 실제 영향 규모 | 미국 NCDB(2018–20) cT1N0 HR+ 환자: ribociclib을 빼면 림프절 병리가 없어 결정이 바뀌는 비율은 폐경 후 2.5%, 폐경 전 12.6% | Wanis et al., *Cancer* 2025 |

**결론 문장 (슬라이드 4 하단):** 수술 없이도 림프절 위험을 가늠할 근거가 필요하다. 모듈 2가 답하려는 질문이다.

**발표 포인트:** "수술을 다시 늘리자"가 아니라 **"수술 없이 정보를 보완하자"**가 우리 입장이다. 반대 근거를 함께 말하면 설득력이 올라간다.

---

## 2. 시중 · 학계 모델과의 비교 (슬라이드 5–7)

### 2-1. 기존 방법 비교표 (슬라이드 5)

| 방법 | 시점 · 입력 | 보고된 성능 | 한계 | 출처 |
|---|---|---|---|---|
| 겨드랑이 초음파 (± 바늘 생검) | 수술 전 · 영상 | 민감도 51%, 특이도 거의 100% | 작은 전이 · 미세 전이를 놓침 | Le Boulc'h 2021 |
| 임상변수 모델 (노모그램 · 회귀) | 수술 전 · 나이, 크기, 등급, 마커 | **[BCNB에서 직접 측정 → 기준선 ①]** | 종양의 생김새 정보가 없음 | — (우리가 측정) |
| 영상 딥러닝 · 라디오믹스 | 수술 전 · 초음파, MRI | AUC 0.74–0.89 (연구별). 임상+라디오믹스 모델 AUC 0.886 (Bove et al.) | 장비 · 기관 편차, 영상 원본 필요 | *Front Oncol* 2025 (10.3389/fonc.2025.1591858) 서론 |
| 림프절 슬라이드 판독 AI (Paige Lymph Node 등) | **수술 후** · 림프절 H&E | H&E 림프절 슬라이드 3.2만 장 이상으로 학습, "거의 완벽한 민감도"(회사 발표, 병리의 3명 · 148명 연구) | 수술 뒤 판독 보조라 수술 전 결정에는 못 씀 | Paige 보도자료 2022 · 2023 |
| 생검 H&E 딥러닝 (**DL-CNB**) | 수술 전 · 생검 H&E | 독립 테스트 AUC 0.816, 임상 결합 0.831 | 단일 기관(중국) 데이터, 상용 제품 미확인 | Xu et al., *Front Oncol* 2021 |
| 초음파 + 생검 병리 융합 | 수술 전 · 영상 + H&E | 211명 단일 기관 연구 | 저자 스스로 "최적은 아닌 성능"이라 밝힘, 소규모 | *Front Oncol* 2025 |

**Paige 제품 상태 (2026-11 기준 확인 필요)**
- 2022년 3월 출시, 2022년 4월 CE-IVD · UKCA 인증
- 2023년 10월 FDA 혁신의료기기(Breakthrough Device) 지정
- 미국에서는 "연구용(Research Use Only)"이며 진단에 쓸 수 없음 (보도자료 각주 기준)
- → 발표 직전에 FDA 허가 여부가 바뀌었는지 공식 사이트에서 다시 확인할 것

### 2-2. 포지셔닝 2×2 (슬라이드 6)

|  | 수술 전 (결정 전에 쓸 수 있음) | 수술 후 (정답 확인 단계) |
|---|---|---|
| **영상** | 초음파 · 영상 딥러닝: 임상 표준, 연구 다수, 민감도의 한계 | 해당 없음 |
| **병리 슬라이드** | **생검 H&E → 전이 예측 = 모듈 2.** 연구 단계, 공개 데이터(BCNB)와 베이스라인 코드가 있어 시작 가능 | 림프절 판독 AI: CAMELYON 계열 AUC 0.95 이상, 상용 제품 있음 → **범위에서 제외** |

- 근거: `research_datasets_models.md` 5장의 "pN 판독 보조는 이미 AUC 0.95 이상이고 상용 제품도 있어 다루지 않음", "상용 제품은 확인되지 않았습니다"
- 장점: 추가 검사나 비용 없이 **원래 찍는 생검 슬라이드를 다시 쓴다**

### 2-3. 베이스라인과 차별점 (슬라이드 7)

**베이스라인: DL-CNB** (Xu et al., *Front Oncol* 2021, BCNB 원저자)
- 생검 WSI의 종양 영역 → VGG16_BN 특징 → attention MIL(AMIL)
- 독립 테스트 AUC 0.816 → 임상변수 결합(DL-CNB+C) 0.831
- 대상: 임상적 · 영상에서 림프절 음성인 조기 유방암 (제외 기준: 촉진 또는 영상 양성 림프절)
- 코드 공개: <https://www.github.com/bupt-ai-cz/BALNMP>
- 후속 연구: DLCNBC-WS (arXiv 2310.04187) — 같은 BCNB로 종양 분할 단계를 줄인 MIL 파이프라인

**우리 차별점 (5가지)**
1. **외부 검증**: TCGA 절제 슬라이드로 검증 (생검 ≠ 절제라는 차이를 결과 해석에 명시)
2. **임상변수 기준선**: 임상만 쓴 로지스틱 회귀와 비교해 이미지가 더해 주는 몫을 숫자로 보임
3. **보정과 임계값**: temperature scaling, 민감도 · NPV 우선 임계값, calibration curve, decision curve
4. **3구간 출력**: N0 / 1–2개 / 3개 이상 (ACOSOG Z0011 기준)
5. **encoder 비교**: ImageNet ResNet50(기본) vs 대안

**비교 실험 설계** (`research_datasets_models.md` 5장)
① 임상변수만 로지스틱 회귀 → ② DL-CNB 재현 → ③ 우리 모델 → ④ 우리 모델 + 임상

---

## 3. 프로젝트 안에서 모듈 2의 역할 (슬라이드 8–9)

### 3-1. 치료 경로 위의 네 지점 (슬라이드 8)

| 단계 | 역할 | 모듈 2가 주는 것 |
|---|---|---|
| **S2 생검** (결과 생성 ●) | 생검 H&E + 임상정보로 첫 예측 | 전이 확률 P(N+), 3구간 |
| **S4 치료 계획** (결과 생성 ●) | 다학제 회의 참고 | 영상은 N0인데 위험이 높으면 "겨드랑이 초음파 재검" 권고 |
| **S5 수술** (결과 생성 ●) | 겨드랑이 범위 계획 | 감시림프절 생검 vs 곽청술 계획 참고 |
| **S6 수술 후 병리** (검증 ○) | 실제 pN과 대조 | 예측 구간 검증, 성능 기록 |

- **입력:** 생검 H&E WSI + 나이 · 종양 크기 · 조직형 · ER/PR/HER2 · Ki-67
- **출력:** P(N+), 3구간(N0 / 1–2개 / 3개 이상), attention 히트맵, 권고 문구
- **강조할 점:** 수술 전 단계에서 결과를 내는 유일한 림프절 모듈이다

### 3-2. 다른 모듈과의 연결 (슬라이드 9)

| 연결 | 넘기는 것 | 받는 쪽에서 일어나는 일 |
|---|---|---|
| 모듈 2 → 모듈 4-B (파트 1, BCNB) | 림프절 위험 구간 | 비슷한 생검 환자의 실제 림프절 결과와 나란히 표시 |
| 모듈 2 → 치료 계획 리포트 (S4) | 확률 · 구간 · 권고 문구 | 근거로 실림. 처방 후보는 바꾸지 않음 |
| 모듈 2 → S6 실제 pN | 예측 구간 | 맞았는지 기록, S7 보조요법 리포트에 검증 결과 |

**선행항암 환자 처리** (모듈 지도 "선행항암 환자 분류")

| 단계 | 처리 | 이유 |
|---|---|---|
| S2 · S4 | 그대로 실행 | 생검은 항암 전이라 학습 데이터와 같은 조직 |
| S5 | 참고만 ("항암 전 위험"으로 표시) | 항암으로 림프절 상태가 바뀜 |
| S6 검증 | 하지 않음 | `ypN`은 항암 영향을 받은 값이라 대조할 정답이 아님 |

- 선행항암 환자를 알아보는 방법: 병리 기록의 `yp` 접두어, pCR · RCB 기록, 수술일 이전 투약 이력

**공통 원칙:** 표준 검사를 대신하지 않음 · 화면과 리포트에 "연구용 추정치, 진단 · 처방 아님" 표시 · 결과 JSON에 `stage` 필드

> 모듈 4-B 파트 선택이 파트 2(TCGA)로 정해지면 첫 번째 연결(모듈 2 → 4-B)은 약해진다. 착수 회의 결과에 따라 슬라이드 9를 고칠 것.

---

## 4. 개발 계획: 데이터와 방법

> 근거: `research_datasets_models.md` 0-1(데이터 · 라이선스), 2-2(`wsi_pipeline`), 2-4 · 5장(모듈 2 설계), 3장(공개 원칙).
> **"초안"** 표시가 붙은 값(하이퍼파라미터, 장 수 등)은 이 문서에서 처음 제안하는 것이라 팀 검토가 필요하다.

### 4-1. 데이터

**학습 · 내부 평가: BCNB** (Early Breast Cancer Core-Needle Biopsy WSI)

| 항목 | 내용 |
|---|---|
| 규모 | 조기 유방암 환자 **1,058명**, 환자당 생검(core-needle biopsy) WSI 1장 |
| 함께 오는 것 | 종양 영역 일부 주석(JSON, `positive` · `negative`), 임상 정보 14열(`patient-clinical-data.xlsx`), 원저자 패치(`patches/`) |
| 형식 · 용량 | 슬라이드 `.jpg`, 약 33GB (2026-11-03 다운로드 완료, 1,058장 확인) |
| 공식 분할 | 학습 : 검증 : 테스트 = **6 : 2 : 2** (환자 단위). 실제 630 / 210 / 218명 |
| 접근 | Grand Challenge 인증 + 신청 (**확보 완료**) |
| 라이선스 | 비상업, 데이터 · 수정본 재배포 금지 |

**정답(라벨)으로 쓸 열**

| 열 | 값 | 용도 |
|---|---|---|
| `ALN status` | N0 **655** / N+(1–2) **210** / N+(>2) **193** (N+ 403명, 38%) | 3구간 정답. N0 vs N+로 묶으면 이진 정답 |
| `Number of lymph node metastases` | 0–9개 이상의 실제 개수 | 구간을 직접 만들 때 확인용, 개수 회귀 · 순서형 학습 실험(Q3) |
| `Surgical` | 곽청술 974명 / 감시림프절 생검 84명 | 라벨 신뢰도 해석용 (대부분 곽청술이라 개수가 정확) |

**입력으로 쓸 임상변수 후보**

| 열 | 비고 |
|---|---|
| `Age(years)` | 연속값 |
| `Tumour Size(cm)` | 연속값 |
| `Tumour Type` | 범주형 (원-핫) |
| `Histological grading` | **132명 결측** → 결측 표시 변수를 추가 |
| ER, PR, HER2, Ki67 | BCNB의 병리의 판독값 |

> **확인할 점 (입력 시점):** 실제 진료에서는 S2(생검 직후)에 IHC 결과가 아직 없을 수 있다. 학습에는 BCNB 판독값을 쓰되, 서비스에서는 (a) S3 IHC 확정값을 쓰는 버전과 (b) 모듈 3 예측값을 쓰는 버전을 나눌지 팀과 정한다. 임상변수를 빼고 이미지만 쓴 모델(비교 실험 ③)이 이 문제의 기준선이 된다.

**외부 검증: TCGA-BRCA** (NCI GDC, open access)

| 항목 | 내용 |
|---|---|
| 슬라이드 | 수술 **절제** H&E 진단 슬라이드 (생검이 아님 → 해석 시 명시) |
| 정답 | `pathologic N`, `number_of_lymphnodes_positive_by_he`(전이 림프절 수) → 같은 3구간 규칙으로 변환 |
| 규모 | **[__장]** (초안: 라벨이 있는 환자 중 300–500장, GPU · 저장공간에 따라 조정) |
| 제외 | 림프절 정보 결측, 저품질 슬라이드, 선행항암 기록이 있는 환자 |
| 공개 | 슬라이드 ID 목록, 라벨 CSV, 추출한 feature 공개 가능 (인용 필요) |

**정제 규칙 (초안)**
- 환자 ID 기준으로 슬라이드 · 라벨 · 임상변수를 하나로 묶고, 라벨이 없는 환자는 뺀다.
- 분할은 BCNB 공식 분할을 그대로 쓴다. 성능 비교가 원저자와 같은 조건이 된다.
- 조직 영역이 거의 없거나 초점이 나간 슬라이드는 전처리 단계에서 걸러 목록을 기록한다.

### 4-2. 전처리: `wsi_pipeline` (직접 구현)

| 단계 | 하는 일 | 도구 · 설정 (초안) |
|---|---|---|
| ① 슬라이드 읽기 | 슬라이드에서 필요한 영역만 읽음 | **BCNB: Pillow** (`.jpg`, `Image.MAX_IMAGE_PIXELS = None`) · **TCGA: OpenSlide** (`.svs`) |
| ② 조직 영역 찾기 | 회색 배경 · 먼지 · **잉크** 제거 | **v2 (2026-11-05 확정, `tissue.py`)**: 1/16 썸네일(JPEG `draft`)의 HSV 채도가 **배경 채도(중앙값) + 10**보다 높은 곳 = 조직. **잉크 제외**: 파랑(B − R > 60), 초록(G − R > 20 & G > B), 거의 검정(max < 60), 7 × 7 팽창. 열림 · 닫힘 연산(5 × 5). v1(채도 + Otsu)은 잉크가 있으면 기준값이 74–127로 치솟아 잉크만 조직으로 잡고 실제 조직을 통째로 놓쳤음 |
| ③ 패치 자르기 | 조직을 바둑판으로 자름 | **BCNB 원본 해상도 그대로**, 256 × 256 px, 겹치지 않게 (원저자와 동일). **칸의 조직 비율 ≥ 0.5인 칸만 사용** (2026-11-04 확정) |
| ④ 색 보정 | 기관 · 스캐너마다 다른 색감을 맞춤 | Macenko 정규화 |
| ⑤ 특징 추출 | 패치마다 특징 벡터 생성 (가장 오래 걸림, GPU) | torchvision **ImageNet ResNet50** (기본) |
| ⑥ 저장 | 슬라이드마다 "패치 벡터 + 패치 좌표" 저장 | `.h5` |

**BCNB 데이터 확인 결과 (2026-11-04)**

| 항목 | 확인한 내용 |
|---|---|
| 폴더 구성 | `WSIs/`(슬라이드 `{환자번호}.jpg` + 주석 `{환자번호}.json`), `patches/`(원저자 패치, 환자별 폴더), `dataset-splitting/`(`train_id.txt` · `val_id.txt` · `test_id.txt`, 환자 번호 목록), `patient-clinical-data.xlsx`, `README.txt` |
| 슬라이드 형식 | `.jpg`. 예: `1.jpg` = 11,486 × 31,001 px. JFIF 메타데이터만 있고 **dpi · 배율 정보 없음** |
| 배율 · 픽셀 크기 | README와 원저자 논문(Xu et al. 2021) Methods 모두 **스캐너 배율 · μm/pixel 미기재**. 공개 데이터셋 리뷰에도 스캐너(iScan Coreo)만 있고 픽셀 크기는 빈칸 |
| 원저자 패치 해상도 | 원저자 패치 `patches/1/1_0_0_0.jpg`를 `1.jpg`에서 템플릿 매칭으로 찾음. **원본 해상도 가설 일치 점수 0.872** vs 절반 축소 가설 0.313 → 원저자는 **축소 없이 원본 해상도에서 256 × 256**으로 잘랐음 |
| 원저자 패치 이름 규칙 | `{환자번호}_{종양영역번호}_{가로위치}_{세로위치}.jpg` (**확정**). 위치는 해당 종양 영역을 감싸는 사각형의 왼쪽 위 모서리 기준 오프셋(256 px 간격). 근거: 1번 환자 영역 0의 꼭짓점 최솟값 (x=3104, y=25073)이 `1_0_0_0.jpg`의 템플릿 매칭 위치와 정확히 일치. 사각형 안에서도 빈 공간이 많은 칸은 빠짐(BALNMP: 빈 비율 0.3 초과 패치 제외) |
| 원저자 패치 수 | 1번 환자 26장 (종양 주석 영역 7곳에서만 자름) → 조직 전체를 자르면 훨씬 많아짐 |
| 주석 json | `{"positive": [{"name": "Annotation 0", "vertices": [[x, y], ...]}, ...], "negative": [...]}`. 좌표는 원본 해상도 픽셀. 1번 환자: positive 7개, negative 0개 |
| 공식 분할 | 학습 630 / 검증 210 / 테스트 218명, 합계 1,058명, 묶음 간 중복 0 (2026-11-04 확인) |
| 조직 비율 기준 결정 | **v2 마스크 기준**, 1,058장 전체 비교: 0.3 → 슬라이드당 패치 중앙값 654장, 원저자 종양 패치 포함률 평균 99% / **0.5 → 598장, 98%** / 0.7 → 537장, 96%. 포함률 = 원저자 종양 패치 면적의 절반 이상이 우리 선택 칸으로 덮인 비율. **0.5로 확정** (v1에서도 0.5 → 96%로 같은 결론) |
| 전체 좌표 추출 | **v2**: `wsi_pipeline/make_coords.py`(`tissue.py` 사용, 이전 이름 `batch_coords.py`)로 1,058장 처리, 오류 0, 약 20분(개인 PC, GPU 불필요). 슬라이드별 `coords_v2/{환자번호}.csv`(x, y), 요약 `summary_v2.csv`(배경 채도, 기준값, 잉크 비율 포함). 전체 패치 약 60만 장 이상. v1 결과(`coords/`, `summary.csv`)는 비교용으로 보관, **사용하지 않음** |
| 잉크 슬라이드 | 잉크가 슬라이드 면적의 1% 이상인 슬라이드 **81개(약 8%)**. v1에서는 이 중 다수가 잉크 패치로 채워졌음 (예: 907번 v1 패치 1,086장 대부분 파란 잉크) → v2에서 해결, 1022 · 907 · 905 · 1002 · 108번 포함률 0% → 96–100% |
| 예외 슬라이드 | 패치 20장 미만: **618번**. 포함률 50% 미만(기준 0.5): **8, 52, 125, 135, 220, 346, 584, 618번** → 겹쳐 그리기로 원인 확인 예정. **803번**: 연한 점액성 바탕이라 일부 누락(포함률 58%, 패치 75장), 학습에는 사용. **346번**: 이미지 4,128 × 4,586으로 작고 주석 좌표가 이미지 밖(y 음수 포함) → "종양 주석 영역만 쓰기" 실험에서 제외 |
| 원저자 패치 매핑 | 패치 이름의 종양영역번호 = 주석 목록의 **순서**(이름 아님). 근거: 260번은 주석 이름에 7번이 빠져 있는데 순서 기준 일치 점수 0.62 vs 이름 기준 0.11 |

> **남은 과제:** 실제 픽셀 크기(μm/pixel)는 아직 모른다. TCGA(.svs, 배율 정보 있음)로 외부 검증할 때 해상도를 맞추려면 필요하므로, 원저자 문의(czhu@bupt.edu.cn) 또는 세포 크기(적혈구 약 7–8 μm) 기반 추정으로 확인한다.

**비교할 선택지**
- **패치 영역:** BCNB 종양 주석 영역만 쓰기(DL-CNB 방식) vs 조직 전체 쓰기. 주석은 일부 영역에만 있으므로 전체 조직 버전이 기본이 될 가능성이 높다. 1번 환자 확인 결과 슬라이드 중앙은 종양이 아니라 간질이었다 → 조직 전체를 쓰면 종양이 아닌 패치가 많이 섞인다는 점을 결과 해석에 반영.
- **encoder:** ResNet50 기본. 대안 병리 모델은 약관을 확인한 뒤 비교 실험으로만 쓴다 (6-1 Q2).

### 4-3. 모델 구조

```
생검 H&E WSI ─ 조직 분할 ─ (종양 영역) ─ 원본 해상도 256 패치 ─ encoder ─ ABMIL ─ 슬라이드 벡터 ─┐
임상변수 (나이, 종양 크기, 조직형, 등급, ER/PR/HER2, Ki-67) ─ MLP ──────────────────┴─ fusion
   → ① P(N+)   ② 3구간 (N0 / 1–2개 / 3개 이상)
                                         └ attention 가중치 → 히트맵
```

| 구성 요소 | 설계 (초안) |
|---|---|
| 슬라이드 집계 | gated attention MIL(ABMIL). 패치별 attention 가중치가 히트맵이 됨 |
| 임상 분기 | 2층 MLP. 연속값은 표준화, 범주형은 원-핫, 결측은 표시 변수 |
| 융합 | 슬라이드 벡터와 임상 벡터를 이어 붙임(concat) → 출력 헤드 |
| 출력 헤드 | ① 이진(N0 vs N+) ② 3구간. 두 헤드를 함께 학습(multi-task)하거나 3구간에서 이진 확률을 계산 — 실험으로 결정 (Q3) |
| 확률 보정 | 검증 세트로 temperature scaling |

### 4-4. 학습 설정 (초안)

| 항목 | 설정 |
|---|---|
| 손실 | 가중 cross-entropy (클래스 비율 역수). 3구간은 순서형 손실과 비교 |
| 최적화 | Adam, 학습률 [1e-4], weight decay [1e-5] |
| 조기 종료 | 검증 AUC 기준, patience [10] epoch |
| 반복 | 시드 [3–5]개로 반복해 평균 ± 표준편차 보고 |
| 신뢰구간 | 테스트 세트 bootstrap 1,000회로 95% CI |
| 임계값 | 검증 세트에서 목표 민감도를 넘는 임계값을 고정 → 테스트에서 NPV · 특이도 보고 |

### 4-5. 평가 계획

**지표**

| 목적 | 지표 |
|---|---|
| 판별력 | AUC (이진), 3구간 macro-AUC · 정확도 · 혼동행렬 |
| 놓치지 않기 | 민감도, NPV (고정 임계값에서), 특이도 |
| 확률의 정직함 | calibration curve, ECE, Brier score |
| 임상적 유용성 | decision curve (net benefit) |

**실험 목록**

| 실험 | 비교 | 답하는 질문 |
|---|---|---|
| 기준선 | ① 임상변수 로지스틱 회귀 → ② DL-CNB 재현 → ③ 우리 모델(이미지만) → ④ 우리 모델 + 임상 | 이미지가 더해 주는 몫 (Q1) |
| encoder | ResNet50 vs 대안 | Q2 |
| 패치 영역 | 종양 주석 영역 vs 조직 전체 | 주석 없이도 되는가 |
| 출력 방식 | 다중분류 vs 순서형 vs 개수 회귀 후 구간화 | Q3 |
| 하위군 | ASCO 2025 조건에 가까운 BCNB 하위군 (50세 이상, 2cm 이하, HR+/HER2-) | Q4 |
| 외부 검증 | BCNB 테스트 vs TCGA, 색 보정 유무 | Q5 |
| 해석 | attention 히트맵 vs 병리 소견 | Q6 |

### 4-6. 산출물과 공개 범위

| 산출물 | GitHub 공개 | 비고 |
|---|---|---|
| `wsi_pipeline`, 학습 · 평가 코드 | 공개 | |
| BCNB 다운로드 · 재현 안내 스크립트 | 공개 | 각자 BCNB에서 내려받아 재현 |
| 학습된 모델 가중치 | 공개 | **"BCNB 학습, 비상업 전용"** 표시 |
| 성능 지표 · 그림 (ROC, 보정 곡선, 히트맵 예시) | 공개 | 히트맵 예시에 원본 이미지가 들어가면 BCNB 약관 재확인 |
| BCNB 원본 · 패치 · 라벨 CSV · feature | **비공개** | 약관상 재배포 금지 |
| TCGA 슬라이드 ID 목록 · 라벨 CSV · feature | 공개 가능 | 인용 문구 포함 |

**통합 UI로 넘기는 결과 JSON (초안, 1주차에 팀과 합의)**

```json
{
  "module": "2",
  "stage": "S2",
  "patient_id": "...",
  "p_node_positive": 0.41,
  "bin_probs": {"N0": 0.59, "N1_2": 0.27, "N3plus": 0.14},
  "predicted_bin": "N0",
  "threshold": 0.30,
  "alert": "영상 N0이지만 위험이 높음: 겨드랑이 초음파 재검 권고",
  "heatmap_uri": "...",
  "neoadjuvant": false,
  "disclaimer": "연구용 추정치, 진단 · 처방 아님",
  "model_version": "m2-v0.1 (BCNB, non-commercial)"
}
```

---

## 5. 목표 (슬라이드 10–11)

### 5-1. 세 단계 목표 (슬라이드 10)

| 단계 | 내용 | 근거 |
|---|---|---|
| **최소** (3주 말 점검선) | N0 vs N+ 이진 분류, 파이프라인 완성, DL-CNB 재현, 임상변수 기준선 | `research_datasets_models.md` 9-3 "모듈 2가 늦어지면 이진 분류만 완성" |
| **기본** (발표 목표) | 3구간 + 임상 융합 + calibration, TCGA 외부 검증, 히트맵, 추가 검사 권고 알림 | 이 문서 4장 · `research_datasets_models.md` 5장 |
| **확장** (여유가 있으면) | encoder 비교, 하위군 분석, 결과 JSON을 통합 UI · 리포트에 연결 | 이 문서 4-5 · 4-6 |

### 5-2. 숫자 목표 (팀 합의 필요)

| 지표 | 목표 (초안) | 메모 |
|---|---|---|
| BCNB 테스트 AUC | ≥ **[0.82]** | DL-CNB 0.816 이상. 공식 분할(6:2:2) 기준 |
| NPV / 민감도 | NPV ≥ **[__%]** (민감도 **[__%]**에서) | "추가 검사 권고" 알림 임계값. 모듈 지도 "미리 정할 것" 항목 |
| 보정 (ECE) | ≤ **[__]** | temperature scaling 후 |
| TCGA 외부 AUC | **[측정]** | 목표가 아니라 떨어지는 폭을 정직하게 보고 |

**발표 포인트:** 이 모듈은 "놓치지 않는 것"이 중요하다. 그래서 AUC보다 NPV · 민감도 기준을 합의하는 것이 먼저다.

### 5-3. 6주 일정 (슬라이드 11, 담당 A)

| 주차 | 할 일 (`research_datasets_models.md` 9-2) | 산출물 (초안, 팀 검토 필요) |
|---|---|---|
| 1주 | BCNB 다운로드, 파이프라인 뼈대(조직 분할 · 타일링) | 라벨 표, 결과 JSON 형식 합의 |
| 2주 | BCNB feature 추출 | 슬라이드별 `.h5`, 임상변수 기준선 |
| 3주 | DL-CNB 재현 → **3주 말 중간 점검** | 베이스라인 AUC, 범위 조정 결정 |
| 4주 | encoder 비교, 임상변수 fusion, calibration | 비교표 ①–④, 보정 곡선 |
| 5주 | TCGA feature 추출 → 외부 검증, 히트맵 | 외부 AUC, 히트맵, UI 연결 |
| 6주 | 수요일 기능 동결 → 버그 수정, README · 라이선스, 발표 · 리허설 | 공개 저장소, 최종 발표 |

---

## 6. 연구해볼 거리 (슬라이드 12–13)

### 6-1. 연구 질문 6개 (슬라이드 12)

| # | 질문 | 실험 방법 | 근거 · 메모 |
|---|---|---|---|
| Q1 | 이미지는 임상변수에 무엇을 더할까? | 임상만 · 이미지만 · 융합 비교, AUC 증분 (가능하면 NRI) | 비교 실험 ①–④ |
| Q2 | 어떤 encoder가 생검을 잘 읽을까? | ImageNet ResNet50 vs 병리 전용 모델 | 19개 병리 foundation model을 31개 과제로 비교한 벤치마크에서 CONCH와 Virchow2가 상위 (Neidlinger et al., arXiv 2408.15823). 다만 UNI · CONCH는 접근 승인과 비상업 약관이 있어 **비교 실험으로만** 다룸 (`research_datasets_models.md` 0-1) |
| Q3 | 3구간은 어떻게 학습할까? | 다중분류 vs 순서형(ordinal) 손실 vs 개수 회귀 후 구간화 | BCNB `Number of lymph node metastases` 열(0–9개 이상) 활용 |
| **Q4 (핵심)** | **생검 생략 후보군에서도 맞을까?** | ASCO 2025 조건에 가까운 BCNB 하위군(50세 이상, 2cm 이하, HR+/HER2-)의 성능 | 최근 이슈와 연구가 바로 이어지는 질문. **BCNB에 폐경 여부 · 초음파 결과 · 등급(132명 결측)이 충분하지 않으면 근사 조건임을 밝힐 것** |
| Q5 | 생검에서 절제로 옮겨도 될까? | TCGA 외부 검증의 성능 하락 폭, Macenko 색 보정 유무 비교 | 생검 vs 절제, 기관 · 스캐너 차이 |
| Q6 | 모델은 어디를 보고 있을까? | attention 히트맵을 종양 경계 · 등급 등 병리 소견과 대조 | DL-CNB도 핵 형태 특징으로 해석 가능성을 분석함 |

### 6-2. 리스크와 대응 (슬라이드 13)

| 리스크 | 내용 | 대응 | 근거 |
|---|---|---|---|
| 라벨 불균형 | N0 655 · 1–2개 210 · 3개 이상 193명 (N+ 38%) | 가중 손실, 층화 분할 | BCNB `ALN status` |
| 수술 방식 차이 | 곽청술 974명 · 감시림프절 생검 84명 → 개수 라벨은 정확하지만 요즘 진료(SLNB 위주)와 다름 | 해석 시 명시 | BCNB `Surgical` |
| 결측 | 조직 등급 132명 결측 | 결측 표시 변수 또는 대체, 결측 없는 모델과 비교 | BCNB 임상 14열 |
| 도메인 차이 | 생검(BCNB) vs 절제(TCGA) 슬라이드 | 외부 검증 결과 해석에 명시 | `research_datasets_models.md` 5장 |
| 라이선스 | BCNB 비상업 · 재배포 금지 | 코드 · 가중치 · 지표만 공개. 상업용은 TCGA나 병원 자체 데이터로 재학습 | 같은 문서 0-1, 3장 |
| GPU · 저장공간 | feature 추출에 GPU 1장 기준 하루~며칠, 4명이 각자 추출 | 1주차에 GPU 순서 확정 | 같은 문서 9-4 |

### 6-3. 착수 회의에서 정할 것

1. "추가 검사 권고" 알림 기준 (민감도 · NPV)
2. 임상변수 범위와 결측 처리, 서비스 시점의 마커 입력(IHC 확정값 vs 모듈 3 예측값) (4-1)
3. 결과 JSON 형식 (`stage` 필드 포함) (4-6)
4. 모듈 4-B 파트 선택 (파트 1이면 모듈 2와의 연결이 강해짐)

---

## 7. 예상 질문과 답변 (슬라이드 14 노트)

| 예상 질문 | 답변 방향 |
|---|---|
| 림프절은 사진에 안 찍히는데 어떻게 예측하나? | 종양의 생김새(등급, 침윤 양상, 핵 형태)가 전이 경향과 관련 있다. 원저자 연구에서 독립 테스트 AUC 0.816이 나왔다 |
| 초음파보다 나은가? 대체하나? | 대체가 아니라 보조다. 영상에서 음성인 환자 중 위험군을 골라 추가 검사를 권하는 용도 |
| 왜 수술 후 림프절 판독 AI는 안 하나? | 이미 AUC 0.95 이상이고 상용 제품이 있다. 우리는 수술 전 칸에 집중한다 |
| 상용화할 수 있나? | BCNB는 비상업이라 상업용은 TCGA나 병원 자체 데이터로 재학습해야 한다. 국내는 디지털의료제품법(2025 시행) 체계의 식약처 허가가 필요 (`research_datasets_models.md` 8장) |
| 외부 검증 성능이 떨어지면? | 떨어지는 폭 자체가 결과다. 생검 vs 절제 차이를 명시하고 색 보정 효과를 함께 보고한다 |

---

## 8. 발표 전 확인 체크리스트

- [ ] 표지 `[이름]` 채우기
- [ ] 4장 "초안" 값(TCGA 장 수, 하이퍼파라미터, JSON 형식) 팀 검토
- [ ] 슬라이드에 개발 계획 2–3장 추가 여부 결정 (데이터 · 파이프라인 · 모델 구조)
- [ ] 목표치 `[0.82]`, `[__%]`, `[__]` 팀과 합의
- [ ] BCNB 임상 열에서 Q4 하위군 조건(나이, 크기, HR/HER2, 등급)을 실제로 만들 수 있는지 확인
- [ ] Paige Lymph Node의 FDA 허가 상태 최신 확인 (현재 근거는 2023년 혁신기기 지정까지)
- [ ] Pfob et al. *Lancet Oncol* 원문의 연도 · 권호 확인 (현재 근거는 ASCO Post 2026년 5월 보도)
- [ ] Z0011 원문(Giuliano et al., *JAMA* 2011) 서지 확인 — 일반 지식으로 적은 항목
- [ ] 모듈 4-B 파트 선택 결과에 맞춰 연결표(3-2) 수정

---

## 9. 참고문헌

**임상 시험 · 지침**
1. Gentilini OD, et al. Sentinel lymph node biopsy vs no axillary surgery in patients with small breast cancer and negative results on ultrasonography of axillary lymph nodes: the SOUND randomized clinical trial. *JAMA Oncol* 2023;9(11):1557–1564. <https://pubmed.ncbi.nlm.nih.gov/37733364/>
2. Reimer T, et al. Axillary surgery in breast cancer — primary results of the INSEMA trial. *NEJM* 2024. doi:10.1056/NEJMoa2412063. 요약: <https://esmo.org/oncology-news/omission-of-surgical-axillary-staging-noninferior-to-sentinel-lymph-node-biopsy-in-patients-with-cn0-t1-or-t2-invasive-breast-cancer> · <https://www.breastsurgeons.org/news/?id=124>
3. Park KU, et al. Sentinel lymph node biopsy in early-stage breast cancer: ASCO guideline update. *J Clin Oncol* 2025. <https://ascopubs.org/doi/full/10.1200/JCO-25-00099> · 요약: <https://ascopost.com/issues/june-25-2025/asco-guideline-update-calls-for-omission-of-slnb-in-select-patients-with-early-stage-breast-cancer> · <https://www.consultant360.com/exclusive/2025-asco-guidelines-support-omission-sentinel-lymph-node-biopsy-select-early-stage>

**정보 공백 · 보조요법**
4. Pfob A, et al. 림프절 수술과 CDK4/6 억제제 대상 여부, 무작위 시험 통합 분석. *Lancet Oncol* (ASCO Post 보도 2026-05). <https://ascopost.com/news/may-2026/lymph-node-surgery-and-cdk46-inhibitor-treatment-in-early-breast-cancer/>
5. Axillary surgery in early breast cancer: real-world analysis of the INSEMA trial at three certified university breast cancer centers in Germany. 2025. <https://makadu.live/packages/uploads/2025/09/Axillary-surgery-in-early-breast-cancer-real-world-analysis-of-the.pdf>
6. Axillary surgery in the CDK4/6 inhibitors era: no time to move backward. *Transl Breast Cancer Res*. <https://tbcr.amegroups.org/article/view/120571>
7. Wanis KN, et al. Implications of omitting sentinel lymph node biopsy on adjuvant decision making for patients with small breast cancers. *Cancer* 2025;131:e35910.
8. Montero Macías R, et al. Should sentinel lymph node biopsy be performed in patients with early-stage breast cancer? *J Gynecol Obstet Hum Reprod* 2026. doi:10.1016/j.jogoh.2026.103243

**영상 · 기존 모델**
9. Le Boulc'h M, et al. Pretherapeutic imaging for axillary staging in breast cancer: a systematic review and meta-analysis of ultrasound, MRI and FDG PET. *J Clin Med* 2021;10:1543. <https://pmc.ncbi.nlm.nih.gov/articles/PMC8038849>
10. Stachs A, et al. Accuracy of axillary ultrasound in preoperative nodal staging of breast cancer — size of metastases as limiting factor. *SpringerPlus* 2013;2:350.
11. Xu F, Zhu C, et al. Predicting axillary lymph node metastasis in early breast cancer using deep learning on primary tumor biopsy slides. *Front Oncol* 2021. <https://www.ncbi.nlm.nih.gov/pmc/articles/PMC8551965/> · arXiv 2112.02222 · 코드 <https://www.github.com/bupt-ai-cz/BALNMP>
12. Whole slide multiple instance learning for predicting axillary lymph node metastasis (DLCNBC-WS). arXiv 2310.04187. <https://arxiv.org/abs/2310.04187>
13. Construction of a prediction model for ALNM based on multimodal fusion of ultrasound and pathological images. *Front Oncol* 2025. doi:10.3389/fonc.2025.1591858. <https://www.frontiersin.org/journals/oncology/articles/10.3389/fonc.2025.1591858/full>

**상용 제품 · 기반 모델**
14. Paige Breast Lymph Node 출시 (2022-03). <https://www.businesswire.com/news/home/20220322006217/en> · CE-IVD (2022-04) <https://www.businesswire.com/news/home/20220406005362/en> · FDA 혁신기기 지정 (2023-10) <https://www.businesswire.com/news/home/20231026045607/en>
15. Neidlinger P, et al. Benchmarking foundation models as feature extractors for weakly-supervised computational pathology. arXiv 2408.15823. <https://arxiv.org/abs/2408.15823>

**데이터**
16. BCNB: <https://bupt-ai-cz.github.io/BCNB> · <https://bcnb.grand-challenge.org/>
17. TCGA-BRCA (NCI GDC): <https://portal.gdc.cancer.gov/>

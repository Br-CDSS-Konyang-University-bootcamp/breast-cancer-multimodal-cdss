# 모듈 2 · 수술 전 림프절 전이 예측 (BCNB)

유방암 CDSS 팀 프로젝트의 모듈 2입니다. 수술 전 **생검 H&E 슬라이드**로 겨드랑이 림프절 전이(N0 vs N+) 확률을 내고, 검증 세트에서 미리 정한 임계값(민감도 90% 기준)으로 "전이 의심 / 저위험"을 판정합니다.

> 연구 · 교육용 추정치이며, 진단이나 처방을 대신하지 않습니다. BCNB로 학습한 모델은 **비상업 용도로만** 쓸 수 있습니다.
>
> 최종 모델(2026-12-02부터): **GenBio-PathFM 특징 + gated ABMIL, 사진만** (`mil/final.py`). Powered by GenBio AI.

## 결과 요약 (BCNB 공식 분할 테스트 세트 218명, N+ 84명)

| 모델 | 테스트 AUC (95% CI) | 민감도 | 특이도 | NPV |
|---|---|---|---|---|
| 임상 정보만 (로지스틱 회귀, 5개) | 0.608 (0.530–0.684) | 0.893 | 0.187 | 0.735 |
| 사진 · 종양 주석 영역 (원저자 방식 재구현) | 0.749 (0.687–0.811) | 0.917 | 0.500 | 0.905 |
| 사진 · 조직 전체 (주석 없음) | 0.765 (0.703–0.820) | 0.929 | 0.485 | 0.915 |
| 사진 + 임상 5개 (H-optimus-0, 12월 1일까지 최종) | 0.782 (0.721–0.837) | 0.964 | 0.493 | 0.957 |
| **사진 · 조직 전체, GenBio-PathFM (최종)** | **0.874 (0.826–0.916)** | **0.905** | **0.687** | **0.920** |

- 민감도 · 특이도 · NPV는 **검증 세트에서 고정한 임계값**(Platt 보정된 확률 기준) 그대로 계산했습니다. 테스트 결과를 보고 설정을 바꾸지 않았습니다.
- 위 네 줄은 H-optimus-0 특징입니다. encoder만 GenBio-PathFM(병원 차이 강건성 리더보드 PathoROB 상위 공개 모델, TCGA 결과를 보기 전에 리더보드로만 고름)으로 바꾸고 나머지 설정은 같게 두었습니다. 같은 환자 비교에서 AUC +0.109 (+0.052 ~ +0.171), 특이도 +0.201 (+0.113 ~ +0.288)로 확실히 높았습니다. 테스트(0.874)가 검증(0.810)보다 높아 표본 흔들림이 있을 수 있고, GenBio 사전 학습 데이터에 BCNB는 없고 TCGA는 들어 있습니다 (논문 표 B8). 또 두 모델의 테스트 결과를 본 뒤 최종 모델을 골랐으므로 0.874는 조금 낙관적일 수 있습니다.
- 사진은 임상 정보보다 확실히 낫습니다 (짝지은 bootstrap AUC 차이 +0.157, 95% 구간 +0.059 ~ +0.258).
- 종양 주석 없이(조직 전체) 써도 주석 영역 버전과 차이가 없었습니다 (+0.016, −0.038 ~ +0.074).
- 원저자 DL-CNB(테스트 AUC 0.816, 임상 결합 0.831)보다 약 0.05 낮지만 신뢰구간이 겹칩니다. 착수 때 잡은 목표 AUC 0.82에는 **미달**입니다.
- '전이 의심' 환자에서 AI가 많이 본 상위 10% 조각은 종양 표시와 무작위보다 **3.2배** 더 겹쳤습니다 (주석 정보 없이 학습).
- 생검에 찍힌 종양 면적으로 '저위험' 판정을 보류하는 규칙은 테스트에서 **효과가 없어** 쓰지 않습니다.
- AI가 많이 본 조각은 같은 슬라이드 무작위 조각보다 **상피 세포가 많았습니다** (핵 분할 HoVer-Net, GenBio 최종 모델 0.62 vs 0.39 · 전이 의심 환자 98%, 11월 모델 0.65 vs 0.40 · 97%). 종양 표시 밖을 본 조각도 상피 위주였습니다.
- **외부 검증 (TCGA-BRCA 993명, 다른 기관 수술 슬라이드):** 같은 사진만 모델 · 같은 임계값으로 **AUC 0.545 (0.511–0.581)**, BCNB 테스트 0.765에서 크게 떨어졌습니다. 종양 조각만 넣거나(0.565) 염색 색을 BCNB에 맞춰도(0.539) 회복되지 않았습니다 → 단일 기관 생검 데이터로 학습한 모델은 다른 병원에 그대로 쓸 수 없습니다. GenBio-PathFM은 0.605로 올랐지만 (같은 환자 비교 +0.060, +0.015 ~ +0.102) BCNB 임계값을 그대로 쓰면 민감도가 0.211까지 떨어집니다.
- 3구간(N0 / 1–2개 / 3개 이상)은 N+ 안에서 1–2개 vs 3개 이상 AUC가 검증 0.505 · 테스트 0.366으로 **개수를 구분하지 못해** 제공하지 않습니다.

자세한 결과와 한계: `docs/module2_kickoff_v15.md` 4장 (GenBio 교체 4-11, 조각별 기여 지도 4-12).

## 폴더 구조

```
bcnb-ln-module2/
├─ config.py                 # 데이터 · 결과 경로 (환경변수 BCNB_DATA_DIR, MODULE2_OUT_DIR로도 지정 가능)
├─ wsi_pipeline/
│   ├─ tissue.py             # 조직 찾기 v2 (채도 + 잉크 제외)
│   ├─ make_coords.py        # 1,058장 패치 좌표 (256 × 256, 조직 비율 ≥ 0.5)
│   ├─ author_patches.py     # 원저자 패치 위치 · 포함률 계산
│   ├─ select_annotated.py   # 종양 주석 다각형 안 패치 표시 (주석 영역 버전용)
│   ├─ nuclei.py             # 핵 분할 공용 함수 (HoVer-Net, 배율 ×2.5)
│   ├─ encoders.py           # H-optimus-0 · ResNet50 불러오기
│   └─ extract_features.py   # 패치 특징 추출 → 슬라이드별 .h5
├─ baselines/
│   └─ baseline_clinical.py  # 임상 비교 모델 (임상 정보만 쓴 로지스틱 회귀)
├─ mil/
│   ├─ abmil.py              # gated attention MIL (+ 임상 정보 결합)
│   ├─ train_mil.py          # 학습 · 검증 / --eval-test로 테스트 예측
│   ├─ train_3class.py       # 3구간 학습 (N0 / N+ 1–2개 / 3개 이상)
│   ├─ bins.py               # 3구간 확률 = 이진 확률 × 'N+ 중 3개 이상' 비율 (검증에서 보정)
│   ├─ calibrate.py          # Platt 보정 · 민감도 90% 임계값 (검증에서 정하고 테스트에 적용)
│   ├─ compare.py            # 모델 간 차이의 신뢰구간 (짝지은 bootstrap)
│   ├─ final.py              # 최종 모델 이름 · 버전 (결과 JSON · 그림이 같은 모델을 쓰도록)
│   ├─ contribution.py       # 조각별 기여 지도 (빨강 = 전이 확률을 올린 곳, 파랑 = 내린 곳) · 올린/내린 조각 3장씩
│   ├─ heatmap.py            # (분석용) attention 히트맵 · 주목 조각 · 종양 표시와 겹침
│   ├─ cell_composition.py   # AI가 본 조각의 세포 구성 (핵 분할, 별도 환경 module2_cell)
│   ├─ thumbnails.py         # 슬라이드 썸네일 (저위험 화면 왼쪽 그림)
│   ├─ reliability.py        # 판정 신뢰도 분석 (종양 면적 추정, 저위험 보류 규칙 검증)
│   └─ export_json.py        # 환자별 결과 JSON (통합 UI · 리포트용)
├─ tcga/                     # TCGA 외부 검증: 대상 · 슬라이드 정보 · 배율 시험 · 조각 · 특징 · 평가 · 확인 · 탐색(E1 · E2)
├─ checks/                   # 데이터 확인 · encoder 확인 코드 (탐색 기록)
├─ docs/                     # 계획 · 착수발표 문서, 해설서
└─ outputs/                  # 결과물 (GitHub에 올리지 않음)
```

## 데이터

BCNB 데이터는 **이 저장소에 없습니다.** 약관상 원본 · 수정본(패치, 라벨, 특징 포함)을 재배포할 수 없습니다.

1. [BCNB Grand Challenge](https://bcnb.grand-challenge.org/)에서 접근 권한을 받습니다.
2. [BALNMP 저장소의 다운로드 안내](https://github.com/bupt-ai-cz/BALNMP/blob/main/download_dataset.md)에 따라 내려받습니다 (약 33GB).
3. `config.py`의 `DATA_DIR`를 바꾸거나 환경변수 `BCNB_DATA_DIR`를 지정합니다. 폴더 안에 `WSIs/`, `patches/`, `dataset-splitting/`, `patient-clinical-data.xlsx`가 있어야 합니다.

## 환경

- Python 3.11, `pip install -r requirements.txt`
- PyTorch는 GPU에 맞는 버전을 따로 설치합니다. RTX 5090(Blackwell)은 CUDA 12.8 이상 빌드가 필요합니다:
  `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`
- 추가 패키지: `timm scikit-learn h5py huggingface_hub matplotlib`

결과를 만든 환경 (서버 RTX 5090, conda 환경 `module2`, conda-forge, 2026-11-17 확인):

| 패키지 | 버전 |
|---|---|
| Python | 3.11 |
| torch | 2.11.0+cu128 |
| timm | 1.0.31 |
| scikit-learn | 1.9.1 |
| numpy | 2.4.6 |
| pandas | 3.1.1 |
| scipy | 1.17.1 |
| h5py | 3.16.0 |

서버 공용 계정은 접속하면 `base`로 시작하므로, 작업 전에 `conda activate module2`를 먼저 합니다.
- H-optimus-0 가중치는 첫 실행 때 Hugging Face(`bioptimus/H-optimus-0`)에서 내려받습니다. 필요하면 `hf auth login`.

## 재현 순서

```bash
python wsi_pipeline/make_coords.py                    # 패치 좌표 (CPU, 약 20분)
python checks/check_encoder.py                        # (선택) encoder · 배율 확인
python wsi_pipeline/extract_features.py               # 특징 추출 (GPU, 약 1.5시간)
python wsi_pipeline/select_annotated.py               # 주석 영역 패치 표시
python baselines/baseline_clinical.py                 # 임상 비교 모델
python mil/train_mil.py --patches all                 # 조직 전체
python mil/train_mil.py --patches tumor               # 주석 영역
python mil/train_mil.py --patches all --clinical clin5
python mil/calibrate.py --run all_hoptimus0_clin5     # 검증에서 보정 · 임계값 고정 (다른 모델도 같은 방식)
python mil/calibrate.py --clinical clin5
python mil/train_3class.py                            # 3구간 (임상 5개 포함이 기본)
python mil/bins.py                                    # 검증에서 'N+ 중 3개 이상' 비율 보정
# ---- 여기까지 검증 세트로 모든 설정을 정한 뒤, 테스트는 마지막에 한 번 ----
python mil/train_mil.py --patches all --clinical clin5 --eval-test   # 다른 모델도 같은 방식
python mil/calibrate.py --run all_hoptimus0_clin5 --eval-test
python mil/train_3class.py --eval-test
python mil/bins.py --eval-test
python mil/compare.py
python mil/train_mil.py --patches all --encoder genbio && python mil/calibrate.py --run all_genbio   # 최종 모델 (특징: extract_features.py --encoder genbio, module2_fm)
python mil/contribution.py                            # 결과 화면 그림: 조각별 기여 지도 (전원)
python mil/thumbnails.py                              # (예비) 기여 지도가 없을 때 쓰는 썸네일
# 세포 구성은 별도 환경: conda create -n module2_cell --clone module2 && pip install tiatoolbox==2.1.3
python checks/check_nuclei.py                         # (module2_cell) 핵 분할 배율 시험 → ×2.5
python mil/cell_composition.py && python mil/cell_composition.py --redraw   # (module2_cell)
python mil/reliability.py
python mil/export_json.py
# ---- TCGA 외부 검증 (TCGA 슬라이드 · 임상 표 필요, 평가는 한 번만) ----
python tcga/make_cohort.py && python tcga/slide_info.py   # 대상 · 배율 (openslide)
python tcga/check_scale.py                            # (module2_cell) TCGA로 BCNB 배율 재기 → 0.38 µm/px
python tcga/make_tiles.py && python tcga/extract_features.py
python tcga/evaluate.py                               # 정식 결과
python tcga/sanity_check.py && python tcga/explore_tumor_only.py && python tcga/explore_color.py   # 확인 · 탐색
```

GPU 번호는 `CUDA_VISIBLE_DEVICES=1 python ...`처럼 지정합니다.

## 확정된 설정

| 단계 | 설정 |
|---|---|
| 슬라이드 읽기 | BCNB는 `.jpg`라 Pillow 사용 (`Image.MAX_IMAGE_PIXELS = None`) |
| 조직 찾기 | 1/16 썸네일 채도 > 배경 채도 + 10, 파란 · 초록 잉크와 검은 부분 제외 (Otsu는 잉크 때문에 실패) |
| 패치 | 원본 해상도 256 × 256 (원저자와 같음), 겹치지 않게, 조직 비율 ≥ 0.5 → 슬라이드당 중앙값 598장 |
| encoder | 최종: GenBio-PathFM (커밋 `6eab2a4` 고정, bf16, 4,608차원). 비교: H-optimus-0 (Apache 2.0). 둘 다 고정, 256 → 224로 줄여 입력, 색 보정 없음 |
| MIL | gated attention MIL, 가중 손실, Adam (lr 1e-4, wd 1e-5), 검증 AUC로 조기 종료(인내 10), 시드 3개 평균, 큰 슬라이드는 학습 때 4,096조각까지 무작위 |
| 임상 정보 | 최종 모델은 사진만. H-optimus-0 모델에서는 나이 · 종양 크기 · ER · PR · HER2를 결합 (8개는 효과 없어 제외) |
| 그림 | 조각별 기여 지도: 판정 층이 선형이라 로짓 = Σ 조각 몫 + 고정값으로 정확히 나뉨 (다시 학습 없음). 색 진하기는 슬라이드 안에서만 비교 |
| 학습 제외 | 주석 좌표 오류 5장(125, 346, 572, 732, 870) + 종양 표시 패치 0장(618), 모두 학습 세트 → 학습 624명 |
| 확률 · 판정 | Platt 보정, 검증 세트에서 민감도 90% 이상이 되는 가장 높은 임계값으로 고정 |

## 한계

- 단일 기관(BCNB) 생검 데이터로 학습했습니다. **다른 기관(TCGA) 수술 슬라이드에서는 AUC 0.545로 거의 작동하지 않았습니다.** 실제로 쓰려면 다기관 데이터로 학습하고, 쓰려는 병원의 생검으로 검증해야 합니다.
- 최종 모델(GenBio)의 테스트 AUC 0.874는 검증 0.810보다 높아 표본 흔들림이 있을 수 있습니다. GenBio 사전 학습 데이터(논문 표 B8: HistAI · TCGA · GTEx · REG, 약 17.7만 장)에 BCNB는 없지만 **TCGA는 들어 있어**, TCGA 외부 검증에서 GenBio는 본 적 있는 사진을 평가한 셈입니다 (라벨은 보지 않음).
- 민감도 90%를 지키면 괜찮은 환자의 약 3분의 1은 여전히 '전이 의심'으로 분류됩니다 (H-optimus-0 모델은 약 절반).
- 조각별 기여 지도는 '모델이 점수를 낼 때 그 조각이 쓰인 방향'이지, 그 자리에 전이 세포가 있다는 뜻이 아닙니다.
- BCNB의 종양 표시는 종양 일부에만 그려져 있고, 슬라이드 간 염색 진하기 차이가 있습니다.
- BCNB 슬라이드에는 배율(μm/pixel) 정보가 없습니다. TCGA(배율을 앎)를 기준으로 핵 크기를 비교해 **약 0.38 μm/pixel**로 추정했습니다 (처음 '약 0.6' 추정은 잘못이라 바로잡음).

## 라이선스 · 인용

- 코드: [팀에서 정할 라이선스]
- BCNB 데이터와 이 데이터로 학습한 모델은 **비상업 용도로만** 쓸 수 있습니다. 데이터, 패치, 라벨, 특징, 히트맵 그림은 올리지 않습니다.
- H-optimus-0: Bioptimus, Apache 2.0.
- GenBio-PathFM: GenBio AI Community License (비상업 전용, 기반 모델 증류 금지, 결과물 배포 시 라이선스 사본 · Notice · **"Powered by GenBio AI"** 표기, 결과를 서비스로 제공하는 것은 비상업 사용이 아님). 최종 모델의 결과 JSON에는 `powered_by`가 들어갑니다.
- BCNB 사용 시 인용: Xu F, et al. *Predicting Axillary Lymph Node Metastasis in Early Breast Cancer Using Deep Learning on Primary Tumor Biopsy Slides.* Front Oncol 2021;11:759007.

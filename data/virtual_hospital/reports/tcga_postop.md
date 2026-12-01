# TCGA ① (수술 후) 가상환자 세트 — 생성 보고

mini 커밋: `435f0438` · 실행: `python -m src.virtual_hospital.scripts.build`

## 인원

| 항목 | 수 |
|---|---|
| 세트 (관문 통과) | 692 |
| 뺀 환자: S-02 | 8 |
| 뺀 환자: S-03 | 2 |
| 뺀 환자: S-04 | 83 |
| 뺀 환자: S-07 | 27 |
| 뺀 환자: S-08 | 8 |
| 뺀 환자: S-09 | 2 |
| 뺀 환자: S-10 | 37 |
| 넘길 목록 (실제 값 원인) | 0 |

아형 (규칙 판정): HR+/HER2- 458, HER2+ 117, TNBC 117

## 칸 출처 (present 칸 수)

| origin | 규칙 | 칸 수 |
|---|---|---|
| derived | D-01 | 692 |
| derived | D-03 | 692 |
| derived | D-05 | 949 |
| derived | D-06 | 101 |
| derived | D-06, D-05 | 13 |
| derived | D-06, D-11, D-05 | 1 |
| derived | D-08 | 288 |
| derived | D-11 | 1 |
| derived | D-13 | 692 |
| real | D-09 | 128 |
| real | M-01 | 10475 |
| real | M-05 | 668 |
| synthetic | Y-01 | 692 |
| synthetic | Y-02 | 44 |
| synthetic | Y-04 | 692 |
| synthetic | Y-05 | 24 |
| synthetic | Y-06 | 968 |
| synthetic | Y-07 | 278 |

## 검증

### V1 복사 — 통과

```
{
 "checks": {
  "나이": 692,
  "ER 판정": 692,
  "PR 판정": 692,
  "pT": 692,
  "grade (Nottingham)": 668,
  "pM": 457,
  "병기군": 692,
  "HER2 IHC 점수": 429
 },
 "mismatch": []
}
```

### V2 계산 — 통과

```
{
 "n": 692,
 "mismatch": []
}
```

### V3 분포 — 통과

```
{
 "폐경 (실제 %, 다시 만든 %, 806명)": {
  "premenopausal": [
   23.4,
   23.0
  ],
  "postmenopausal": [
   72.7,
   73.2
  ],
  "perimenopausal": [
   3.8,
   3.8
  ]
 },
 "폐경 최대 차이 %p": 0.5,
 "receptors.er_percent 구간 최대 차이 %p (경계 밖 양성 340명)": 1.5,
 "receptors.pr_percent 구간 최대 차이 %p (경계 밖 양성 238명)": 2.1,
 "기준 %p": 5.0
}
```

### V4 관계 — 통과

```
{
 "Ki-67 높음 비율 (PAM50별)": {
  "BRCA_Her2": 0.79,
  "BRCA_LumA": 0.28,
  "BRCA_Normal": 0.42,
  "BRCA_LumB": 0.71,
  "BRCA_Basal": 0.75,
  "?": 0.37
 },
 "grade 3 비율 (아형별)": {
  "HER2+": 0.42,
  "HR+/HER2-": 0.24,
  "TNBC": 0.81
 },
 "기대": "LumA < LumB, HR+/HER2- < TNBC"
}
```

### V6 이미지 좌표 — 통과

```
{
 "n": 741,
 "mismatch": []
}
```

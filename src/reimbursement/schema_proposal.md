# schemas/chunk.json 개정안 (D 제안, 4명 검토 필요)

근거: B의 급여 청킹 설계 문서 `reimbursement_chunking_design.md`(2026-10-16)와 `reimbursement_field_values.csv`의 output 행.
2026-10-21 현재: 아래 "`reimbursement`에 더할 칸"은 main의 `chunk.json`에 합쳐졌다. 남은 것은 청크 최상위 `text_normalized`
(회의 1)와 `copay` 설명(회의 3)이고, PR `schema/chunk-text-normalized`로 올린다.
합쳐지기 전까지 D는 공용 스키마에 없는 칸만 더해 검사한다 (`chunks.REIMBURSEMENT_EXTENSION`, `TOP_LEVEL_EXTENSION`).

## `reimbursement`에 더할 칸

| 칸 | 형식 | 값 | 설계 근거 |
|---|---|---|---|
| `stage` | enum | neoadjuvant, adjuvant, palliative_endocrine, palliative_chemo, combination, supportive | §2.1 L2, csv output L2 |
| `her2_section` | enum 또는 null | positive, negative | §2.1, 선행화학요법 소단원만 |
| `line_rule` | enum 또는 null | 1차, 1차 이상, 2차, 2차 이상, 3차 이상 | §2.1, §3.1 |
| `history` | 배열 | `{notice_no, effective_from}` (시행일 순) | §2.4 |
| `regimen_parsed` | 객체 | `sequence`, `optional_drugs`, `routes`, `copay_by_drug`, `fixed_dose_combination` | §8.4 |
| `regimen_list` | 배열 | `{regimen, setting, drugs}` (G-CSF 예방 요법 목록) | §10.2 |
| `combination` | 객체 | `added_drug[]`, `added_drug_coverage`(비급여, 100/100, null; 40장 행은 표시가 없으면 100/100, 2026-12-01), `base_regimen[]` | §1.4, §2.1 |
| `conditions_inherited_from` | 문자열 또는 null | 예: `r01` (병합 셀을 물려받은 위 연번) | §2.2 |
| `regimens` | 배열 | `{drugs, optional, steps?, copay_by_drug}` (인정 요법, 아래 "`reimbursement.regimens`") | B 요청 2026-11-26, `chunk.json`에 넣음 (4명 검토) |

## 청크 최상위에 더할 칸

| 칸 | 형식 | 값 | 근거 |
|---|---|---|---|
| `text_normalized` | 문자열 (필수 아님) | NFKC 정규화한 본문 (판정용, ①→1, ㎝→cm). 인용과 의미 검색은 `text` | 설계 §5. 최상위에 둔다 (회의 1 결정, 2026-10-21) |

회의 1 결정 (2026-10-21): 최상위로 옮기되 필수 칸으로 두지 않는다. ESMO 지침은 영어라 이미 정리된 글이어서 이 칸이 필요 없고,
필수로 하면 지침 청크를 모두 고쳐야 한다. 검색은 지금처럼 원문 `text`로 한다 (C의 색인은 `text`로 의미 검색, 급여 검색은 문장이
아니라 약 이름·날짜로 거름). 그래서 칸을 옮겨도 C 검색 코드는 바뀌지 않는다. `schemas/chunk.json`은 공용 파일이라 4명 검토가 필요하다.

## `reimbursement.copay`

요법 전체에 하나로 정해질 때만 값을 두고, 일부 약제에만 붙은 값은 `null`이다. 약제별 값은 `regimen_parsed.copay_by_drug`에 있다
(아래 "copay와 regimen_parsed.copay_by_drug", 2026-10-20 D 반영).

## `reimbursement.regimens` (인정 요법, B 제안 형식, 2026-11-26)

B 요청(OFS+AI 급여 판정 복구 PR): 행의 `drugs`에는 같이 쓰는 약과 골라 쓰는 약이 섞여 있다. 예를 들어 bc-adj-r04의
goserelin, leuprolide는 둘 중 하나다. 그래서 행이 인정하는 약 조합을 하나씩 적는다. `drugs`(검색용)와 `regimen_parsed`는 그대로 둔다.
`schemas/chunk.json`의 `reimbursement.regimens`에 넣었다 (D 코드와 같은 PR, 4명 검토). 필수 칸이 아니라 지침 청크와
이 칸이 없는 옛 급여 청크도 그대로 통과한다.

```json
"regimens": [
  {"drugs": ["anastrozole", "goserelin"], "optional": ["abemaciclib"],
   "copay_by_drug": {"anastrozole": "급여", "goserelin": "급여", "abemaciclib": "100/100"}},
  {"drugs": ["anastrozole", "leuprolide"], "optional": ["abemaciclib"],
   "copay_by_drug": {"anastrozole": "급여", "leuprolide": "급여", "abemaciclib": "100/100"}}
]
```

| 칸 | 뜻 |
|---|---|
| `drugs` | 같이 쓰는 약 (순차 요법이면 모든 단계의 약) |
| `optional` | 더해도 되는 약 (`±` 약, 보조요법 주2의 abemaciclib 병용) |
| `steps` | 순차 요법(`→`)일 때만. 단계마다 약 목록 |
| `copay_by_drug` | `drugs`와 `optional`의 약마다 급여, 30/100, 50/100, 100/100, 비급여. 값이 적히지 않은 약은 급여 (40장 병용 행은 아래 예외). `chunk.json` enum의 '확인 필요'는 2026-12-01 팀 결정 뒤 만드는 곳이 없다 |
| `phase` | 선행요법 행에 수술 후 단계가 있을 때만. `neoadjuvant`(수술 전) 또는 `adjuvant`(수술 후 이어 씀). 없으면 행의 단계 |

펼치는 규칙 (`chunks.build_regimens`):

- 'LHRH agonist'는 goserelin, leuprolide 중 하나다 (공고: '4주 간격의 goserelin과 leuprolide만 인정'). 요법을 약마다 따로 만든다.
- 'AC/EC'(combo-r21 2단계)는 doxorubicin 쪽과 epirubicin 쪽으로 나눈다.
- '[A → B → C] + X'는 X를 모든 단계에 넣는다 (선행 HER2 양성 연번 1).
- 40장 'olaparib + 내분비요법'은 그 행 급여 요법 칸(`combination.base_regimen`)의 요법마다 olaparib을 더한다 (12개).
- 행에 '※ 폐경 전 여성의 경우 4주 간격의 goserelin 혹은 leuprolide를 함께 투여해야 함'이 있으면, LHRH 없는 요법과 goserelin,
  leuprolide를 하나씩 더한 요법을 둔다 (고식적 내분비 1차 ribociclib 2행, 2차 이상 palbociclib·abemaciclib + fulvestrant 2행,
  combo-r30). 폐경 전인지는 조건(`menopause`)으로 가린다.
- 본인부담은 요법 글의 'X(30/100)', 'X (비급여)', 각주·40장 추가 약제의 급여(`combination.added_drug_coverage`)에서 가져온다.
  고정용량 복합제(`fixed_dose_combination`)의 본인부담은 제형 하나에만 붙어 여기에 넣지 않는다.
- 40장 병용 행 (2026-12-01, B #175 후속과 같은 해석): 40장 머리말에 따라 급여 요법 칸(기존 항암요법)의 약만 기존 본인부담률을
  따르고, 더한 약은 약값 전액본인부담(U항, 100/100)이나 비급여다. 비급여 약은 '(비급여)'로 적혀 있으므로(r22, r23, r30),
  표시가 없는 추가 약제는 100/100이다 (총칙 '허가 범위이지만 급여 범위 이외에 투여하는 경우에는 약값 전액을 환자가 부담함'과 같음).
  `combination.added_drug_coverage`도 같은 값이다. 2026-11-01 책자: r21·r24·r25 pembrolizumab, r26~r29 ribociclib, r31 olaparib.
  급여 요법 칸에도 추가 약제에도 없는 약은 기존 요법 밖의 타 항암제라 100/100이다. 다만 'A/B'처럼 공고가 대체 요법을 직접
  적었고, 9장 같은 치료 단계에 그 요법의 급여 행이 있으며 그 행의 조건이 40장 행의 조건을 모두 포함하면 급여다
  (A·B·D 결정 2026-12-01, 팀 해석이고 심평원 확인 전). combo-r21: paclitaxel·doxorubicin·cyclophosphamide 급여(기존 요법
  AC → paclitaxel), epirubicin 급여('AC/EC'의 EC는 9장 선행 HER2 음성 r05의 급여 요법이고, r21 조건 TNBC + stage II~III는
  r05 조건 HER2 음성 + stage II~III를 모두 만족), carboplatin 100/100(9장 선행 행에 carboplatin 요법 없음), pembrolizumab
  100/100(추가 약제). 코드는 9장 같은 단계에 요법이 있는지만 보고(`build_regimens(same_stage=…)`), 조건 포함 관계는
  `tests/reimbursement/test_team_decisions.py`가 본다 (두 행 조건이 바뀌면 시험이 실패해 다시 보게 한다).
- 40장 '공고 범위 제외' (2026-12-01 결정, 칸을 새로 두지 않음):
  - r24(pembrolizumab + paclitaxel): 비고가 '공고 범위 제외'뿐이라 행 전체 제외. 조건의 `human_review`에 원문 그대로 두고
    B가 그 문구로 행을 뺀다. 1차는 제2025-272호로 9장 고식 1차 r06이 되었고, 2차 이상은 급여 경로가 없다.
  - r25(pembrolizumab + gemcitabine + carboplatin): 비고가 '단, (※)에 의해 투여한 환자에 한하여 적용됨'과 '공고 범위 제외'.
    (※)는 선행·보조에서 anthracycline·taxane을 받은 환자의 첫 고식 요법을 1차로 간주하는 허용 문구이고, 그 (※) 환자는
    제2025-272호로 9장 고식 1차 r07(이전 면역관문억제제 없음)로 옮겨 갔다. 고식 항암을 받은 실제 2차 이상 환자에게는 r25가
    남는다. 그래서 `counts_as_prior_line`의 (※) 간주 갈래를 빼고, 두 비고 문구는 `notes`로 옮겼다 (원문 그대로).
  - 이 해석 문장은 공고 원문이 아니라서 조건(`notes` 등)에는 넣지 않는다. 조건의 문구 칸은 공고 원문 구절만 받는다
    (원문 검사가 문구 하나라도 원문에 없으면 그 행 조건을 버림).
- 선행 HER2 행(bc-neo-her2pos 연번 1~6)은 수술 후 이어 쓰는 요법을 `phase: adjuvant` 항목으로 더하고, 수술 전 요법에는
  `phase: neoadjuvant`를 붙인다 (B 검토 #175 2번, 2026-12-01). 같은 pertuzumab이 수술 전 30/100, 수술 후 100/100이라 항목마다
  본인부담을 따로 적는다.
  - 연번 4~6: '※ 허가사항에 따라 수술후보조요법으로 A 또는 B를 시행함'의 A, B (연번 4·5 trastuzumab, trastuzumab + pertuzumab(100/100);
    연번 6 FEC + trastuzumab, FEC + trastuzumab + pertuzumab(100/100)).
  - 연번 1~3: '(선행화학요법과 수술후보조요법을 합한 총 trastuzumab 투여 주기: 18주기 이하)'에서 trastuzumab.
  - 단원 머리말의 '선행화학요법에 효과가 있는 경우' 수술 후 이어 쓴다는 조건은 칸으로 두지 않았다 (머리말 글에 남아 있음).
- 요법 글에서 약을 못 찾은 자리가 있으면 `[]`로 두고 사람이 확인한다. Ⅳ 기타 약제(G-CSF 등)는 요법이 아니라 칸이 없다.

2026-11-01 책자: 요법 행 121개 모두 펼쳐진다 (요법 151개, 요법 2개 이상인 행 15개).

### `human_review` 재분류 (B 제안, D 검토 2026-12-02)

B 판정은 `human_review`에 문구가 하나라도 있으면 그 행을 늘 '조건 확인 필요'로 둔다. 그래서 `human_review`에는 환자를 급여에서
뺄 수 있는데 데이터로 판정할 수 없는 조건만 두고, 안내·기관 요건·급여를 넓히기만 하는 예외는 `notes`로 옮겼다 (LLM 규칙 7번도 같게 고침).

| 행 (12월판) | 문구 | 처리 | 이유 |
|---|---|---|---|
| bc-adj-r01·r02, combo-r26·r27 | ※ 폐경은 약제 전환 시점에 확인되어야 함 | notes | 확인 시점 안내. 폐경 후는 이미 menopause 조건으로 판정 |
| bc-adj-r03 (exemestane) | 같은 문구 | all_of menopause = postmenopausal | 이 행은 '폐경 후'가 따로 없어 이 문구가 유일한 폐경 조건 (B 제안은 notes, D가 바꿈) |
| bc-adj-r01, combo-r26 | (투여기간: 타목시펜을 포함하여 총 5년) | all_of treatment_years ≤ 5, of tamoxifen + anastrozole | r03과 같은 방식 (B 제안대로) |
| bc-pal-endo-1l-r05·r06 | ※ 단, 폐경 전 여성으로 아래 중 하나를 만족하는 경우도 급여 인정함 + 항목 2개 | notes (any_of_exceptions는 이미 있음) | 급여를 넓히는 예외 |
| bc-pal-endo-1l-r01 | 주1. 폐경 전 시행한 수술후보조요법 … 종료 1년 이내 재발한 경우 … 인정함 | notes | 급여를 넓히는 예외 (B 제안은 any_of_exceptions) |
| bc-pal-chemo-1l-r06·r07 | ▪급여인정기관: … | notes | 기관 요건 |
| bc-pal-chemo-1l-r06·r07 | ※ 수술후보조요법 치료 종료 후 6개월 이후 재발한 경우 포함 | 조건 (2026-12-08) | 팀 결정(A 2026-12-08, KEYNOTE-355): 6개월 안 재발은 제외. `prior_drugs not_contains [Chemotherapy, Hormone Therapy, HER2-targeted Therapy, Other Targeted Therapy, Immunotherapy] (of adjuvant)` + `unless days_end_to_recurrence gt 183 (of adjuvant)`. 보조요법을 받지 않았으면 충족(이전 요법 없음이 확정돼야 함), 종료 후 183일 이하 재발(투여 중 재발 포함)은 불충족, 재발일·종료일을 모르면 알 수 없음 |
| combo-r31 | ※ 폐경은 … / 호르몬 수용체 양성인 폐경 전 유방암으로 아래의 하나에 해당하는 경우 | notes (2026-12-09) | 기존 요법(AI 단독, LHRH 병용 등)마다 붙는 조건이다. 40장 머리말 나)대로 B가 기존 요법을 같은 단계(line_rule.stage adjuvant)의 9장 행 중 약이 같은 행(anastrozole → bc-adj-r01, anastrozole + goserelin → r04, tamoxifen → r09 …)으로 따로 판정한다 (B 답변 2026-12-09) |
| supp-zoledronic-b | (항암제 치료 cycle 중 휴약기간 등은 사례별 적용) | notes | 사례별 적용 안내 |

- 예외 문구를 `any_of_exceptions`로 만들지 않은 이유: D의 `any_of_exceptions`는 `any_of` 묶음(전이성·재발성)이 실패해도 통과시키는
  칸이다. 이 예외들의 실제 효과는 차수(폐경 전 조기 재발 환자를 1차로 인정)라 그 칸으로는 표현되지 않는다. notes로 두면
  해당 환자를 1차에서 놓칠 수는 있어도(조건 불충족 쪽), 급여가 아닌데 급여로 판정하는 일은 없다.
- combo-r31: 40장 머리말 나)에 따라 기존 요법은 그 요법의 9장 급여 범위 안이어야 한다. B가 olaparib 행 조건(r31)과 기존 요법의
  9장 수술후보조 행 조건을 따로 판정해 합친다 (둘 다 충족 → 급여, 하나라도 불충족 → 기준 없음, 그 밖 → 확인 필요, 2026-12-09).
  B는 r31의 `line_rule.stage`(adjuvant)로 같은 단계의 9장 행을 찾으므로 이 값을 바꾸면 B에게 알린다.
- 남은 human_review: combo-r24(공고 범위 제외), supp-gcsf-b2, supp-dexrazoxane-1~3
  (나이·병용 제외 등 실제 조건).

### ribociclib 보조요법 '재발 위험이 높은' 확인 기준 (팀 확인 기준, 2026-12-01)

- 대상 행: 40장 combo-r26~r29 (ribociclib + anastrozole·letrozole, 폐경 전이면 + LHRH agonist). 허가사항 칸 원문
  '재발 위험이 높은 2기 및 3기 조기 유방암'.
- 공고와 국내 허가 문구에는 '재발 위험이 높은'의 정의가 없다. 책자의 유일한 정의인 9장 수술후보조 주2(abemaciclib 각주:
  전이된 림프절 4개 이상, 또는 1~3개이면서 종양 크기 ≥ 5 cm 또는 조직학적 3등급)는 abemaciclib 기준이라 ribociclib에 쓰지 않는다.
- 그래서 조건에서는 원문 '재발 위험이 높은'을 `unmapped`로 두어 자동 판정하지 않는다 (늘 조건 확인 필요). 2~3기, HER2 음성,
  HR 양성, 폐경, 투여기간은 자동 판정한다.
- 의사가 확인할 기준 (허가 근거 임상 NATALEE의 등록 기준. 출처: Slamon D, et al. N Engl J Med 2024;390:1080-1091.
  공고·허가 문구 아님):
  - 3기(N0~N3), 2기B(N0·N1), 2기A N1은 해당.
  - 2기A N0이면 조직학적 등급 3, 또는 등급 2이면서 Ki-67 ≥ 20% 또는 유전자 검사 고위험
    (Oncotype DX 재발점수 ≥ 26, Prosigna·MammaPrint·EndoPredict 고위험).
  - 유전자 검사가 필요한 경우는 2기A, 림프절 음성, 등급 2, Ki-67 20% 미만뿐이다. 환자 자료에 유전자 검사는 보고서 원문
    (`genomic_reports`)뿐이라 자동 '불충족'으로 판정하지 않는다.
- 참고 방법 (B): 급여 행 `reimbursement.conditions.unmapped`에 '재발 위험이 높은'이 있으면 위 기준을 이유에 보여 준다.
  행 번호가 아니라 이 문구로 찾는다 (책자가 바뀌어도 안전). 보여 줄 문구는 B 쪽 파일에 두고 이 절을 근거로 건다
  (모듈은 서로의 내부 파일을 읽지 않음). 이 문구가 다른 행에 새로 생기면 D가 알린다.
- 이 기준은 D 청크(조건 `notes` 등)에 넣지 않는다. 조건의 문구 칸은 공고 원문 구절만 받는다.

### olaparib 보조요법 '고위험' (combo-r31, 2026-12-09, 확인 기준은 팀 결정 대기)

- 대상 행: 40장 combo-r31 (olaparib + 내분비요법). 허가사항 칸 원문 'gBRCA 변이 HER2-음성 고위험 조기 유방암'.
- 책자에는 olaparib의 '고위험' 정의가 없다. 9장 수술후보조 주2의 정의(전이된 림프절 4개 이상, 또는 1~3개이면서 종양 크기 ≥ 5 cm
  또는 조직학적 3등급)는 원문이 'Abemaciclib의 허가사항 중 림프절 양성의 재발 위험이 높은 경우라 함은'으로 시작하는
  abemaciclib 기준이라 olaparib에 쓰지 않는다 (ribociclib과 같은 이유). 화면 1의 `high_risk_early.hira`도 이 abemaciclib 기준이다.
- 그래서 조건에서는 '고위험 조기 유방암'을 `unmapped`로 둔다 (자동 판정하지 않음, 늘 조건 확인 필요).
- 의사가 확인할 기준 후보 (허가 근거 임상 OlympiA의 등록 기준. 출처: Tutt ANJ, et al. N Engl J Med 2021;384:2394-2405.
  공고·허가 문구 아님, 식약처 허가사항 원문과 같은지 팀 확인 필요). r31은 내분비요법 병용이라 HR 양성 기준만 해당한다:
  - 수술 먼저: 전이된 림프절 4개 이상 (pN2 이상)
  - 선행요법 뒤: 비관해(non-pCR)이면서 CPS+EG 점수 3 이상
- 이 기준을 자동 판정 칸으로 만들지(예: `positive_ln_count gte 4`), ribociclib처럼 이유에 보여 주기만 할지는 팀이 정한다.
  조건의 문구 칸은 공고 원문 구절만 받으므로, 임상 기준을 조건으로 넣으려면 원문 구절('고위험')에 걸어 넣는 방식을 함께 정해야 한다.

## `reimbursement.conditions` 형식 (§3.5, D와 B 합의 대상)

`all_of`, `any_of`(묶음 안에서 하나 이상, §3.5에 없는 칸이라 추가 제안), `any_of_exceptions`, `line_rule`, `stage_rules`,
`counts_as_prior_line`, `notes`, `human_review`, `unmapped`.
조건 항목은 `{id, field, op, value, text[, of][, unless]}`이다. field 어휘와 환자 JSON 경로는 `conditions.FIELDS`에 있고,
op는 설계의 8개에 `contains`(이전 치료에 있어야 함)를 더했다.

읽는 법 (2026-10-19, 131개 행을 채우며 정한 것):

- `all_of`는 모두 만족해야 한다. `any_of`는 묶음 목록이고, 묶음마다 항목 하나 이상을 만족해야 한다.
- `human_review`·`unmapped`에 글이 있으면 다른 항목을 모두 만족해도 충족이 아니라 알 수 없음(`covered_conditions_unverified`)이다
  (설계 §9.4, `conditions.py` 머리 설명). 판정하지 못한 조건이 남아 있기 때문이다. `notes`는 처방 조건이라 판정에 넣지 않는다.
  예: zoledronic acid 가(고칼슘혈증)는 항목 없이 `unmapped`만 있어, 이 규칙이 없으면 아무 환자나 충족이 된다 (2026-10-29 보류 세트 VC-0133에서 발견).
- `any_of_exceptions`의 각 예외는 `all_of` 항목을 모두 만족하면, `any_of` 묶음이 실패해도 통과로 본다.
  예: '전이성 또는 절제 불가능한 국소 재발성'은 `any_of`에 전이성, 예외에 국소 재발 + 절제 불가.
- `prior_drugs contains [A, B]`는 A와 B를 모두 받은 것이다. `not_contains [A, B]`는 둘 다 받은 적이 없는 것이다.
  'A 또는 B를 받은'은 `any_of` 묶음에 항목을 나눠 넣는다. `prior_failed`도 같다.
- `unless`는 그 항목이 실패해도 unless 조건을 만족하면 통과로 본다 (예: 보조요법 종료 1년 이후 재발).
- 의사 판단으로 대상이 넓어지는 예외('이러한 치료가 부적절한 환자는 예외로 함', '사용할 수 없는 타당한 의사 소견이 있는 경우')는
  `human_review`가 아니라 그 예외가 덮는 본 조건 항목의 `unless`에 `{field: physician_opinion, op: eq, value: true}`로 둔다
  (2026-11-04 D 결정). 환자 JSON에 칸이 없어 unless는 늘 알 수 없음이므로, 본 조건을 만족하면 충족, 만족하지 못하면 불충족 대신
  알 수 없음(의사 확인)이 된다 (B `evaluate_item`: 항목 거짓 + unless 알 수 없음 -> 알 수 없음). `human_review`에 두면 본 조건을
  만족한 환자까지 늘 알 수 없음이 되었다 (VC-0115·0127 eribulin). `physician_opinion`은 unless 밖에 쓰면 버린다 (`check_values`).
  해당 행: 고식적 항암 4다-1·4마-1 eribulin, 4라-19 trastuzumab, 4라-20 lapatinib + capecitabine (anthracycline 항목만 따로 떼어 unless를 붙임).
- `cycles_total`의 `of.drugs [A, B]`는 A나 B가 하나라도 들어간 `treatment_history[]` 항목(요법 하나)의 `cycles.value`를
  항목마다 한 번씩 더한 값이다. 예: 'trastuzumab ± pertuzumab 투여 주기 18주기 이하' -> `of.drugs [trastuzumab, pertuzumab]`,
  'trastuzumab + pertuzumab 6주기' 항목은 6으로 센다 (12가 아님).
- 공고 표현을 칸·값으로 옮기는 기준은 팀 사전 `data/dictionaries/reimbursement_terms.csv`다 (2026-10-20 대조, 테스트로 확인).
  고식적요법은 `of.setting [palliative]`(2026-11-11, 예전 값 metastatic, A 스키마 값 이름 변경에 맞춤), 림프절 양성·음성은 N 병기(선행요법 행은 `cn_status` = 임상 N, 수술후보조요법 행은 `pn_status` = 병리 N.
  사전은 `stage.ptnm.n`만 적음, 2026-10-29 A draft7 체크리스트 §4로 나눔), HER2 음성은 `[negative, low, ultralow]`
  (값은 B의 `biomarker_record` 값 기준. 사전에는 `zero`가 있지만 B는 IHC 0을 `negative`로 내보내고 `zero`를 쓰지 않으므로 뺐다, 2026-10-20),
  국소진행성·전이성은 사전 값(early / locally_advanced / metastatic)을 쓰되 칸은 `biomarker_record.setting.disease`다.
  사전은 `stage.disease_extent`(진단 시)로 적었지만, 스키마 설명("재발 후 상태는 `biomarker_record.setting.disease`")과
  `handoff_to_B.md` §6.1에 따라 원격 재발까지 담은 지금 범위를 쓴다. 그렇지 않으면 원문에 '전이성'만 있는 23행에서
  진단 후 원격 재발한 환자가 빠진다. 국소 재발은 `setting.disease`에 들어가지 않으므로 '재발성'은 `recurrence`로 따로 적는다.
  (사전의 칸을 `setting.disease`로 맞출지 팀에 확인 필요)
- `stage_group`의 `III`는 IIIA~IIIC를 포함한다 (사전: stage Ⅲ = `III`). 판정할 때 하위 병기는 주 병기로 비교한다.
- 병기·크기는 치료 시기에 맞는 칸을 고른다 (A draft7 체크리스트 §4, 2026-10-29 반영). 그 칸이 비면 다른 병기로 대신하지 않고 알 수 없음.

  | 행 | T | N | 크기 (mm, T 범주로 바꾸지 않음) |
  |---|---|---|---|
  | 선행요법 (`bc-neo-*`) | `ct_stage` (`stage.ctnm.t`) | `cn_status` (`stage.ctnm.n`) | `clinical_size_mm` ('직경 > 2㎝' → gt 20) |
  | 수술후보조요법 (`bc-adj-*`, 병용 ribociclib 보조) | `pt_stage` | `pn_status` | `pathologic_size_mm` ('1cm 이상' → gte 10, '1cm를 초과' → gt 10, '> 2 cm' → gt 20) |

  수술후보조요법 칸은 수술 병리 병기다. 수술을 먼저 했으면 `stage.ptnm`·`pathologic_size_mm`, 선행요법 뒤 수술이면
  `stage.yptnm`의 t·n·`residual_size_mm`를 본다 (체크리스트 §4 표 '선행요법 뒤 보조'). 선행요법 중이라 `yptnm`이 `not_done`이면 알 수 없음.
  §4의 예외('처음 병기'를 보는 조건은 조건마다 적음)에 해당하는 원문은 지금 D 행에 없다 (2026-11-02 원문 확인). `stage_group`은
  임상·병리 구분이 없어 그대로 둔다 (A 과제).

## 조건 칸과 화면 1 확정값(`confirmed_state`) 대응 (2026-12-08)

#201·#206부터 B 추천과 급여 조건 판정은 화면 1 확정값만 읽는다 (patient_state는 B 검사 권고에만 씀). `conditions.FIELDS`의 경로는
그대로 둔다: B가 확정값으로 그 모양(patient_state·biomarker_record 모양)을 만들어 판정기에 넘기기 때문이다 (`src/recommend/confirmed_input.py`,
마커·아형·병기 범주는 `biomarker_view`). FIELDS 설명은 LLM 초안 프롬프트에 들어가므로 확정값 칸 이름은 이 표에만 적는다.
확정값에 없는 칸은 patient_state로 채우지 않고 알 수 없음이다.

| 조건 칸 (쓰는 곳 수, 12월판) | 확정값 칸 | 비고 |
|---|---|---|
| `her2`(54) `hr`(40) `er`(1) `subtype`(6) | `markers.HER2`·`ER`·`PR`, `subtype` | HER2 값(low·ultralow 포함)이 같음 |
| `pik3ca`(3) `akt1` `pten` `gbrca`(각 1) `sbrca`(0) | `markers.*` | gBRCA·sBRCA는 하나로 확정, 유전자별 값은 `markers.gBRCA.detail` (판정은 하나라도 양성이면 양성) |
| `pdl1_22c3_cps`(4) | `markers.PD-L1` (positive = 22C3 CPS ≥ 10, 점수는 detail) | 화면 1에서 점수는 고칠 수 없음. 의사가 상태를 바꾸면 상태로 판정하자고 D가 제안 (#201) |
| `menopause`(37) | `menopausal_status` | peri → premenopausal로 확정. D의 '폐경 전'은 premenopausal·perimenopausal을 모두 받아 같음 |
| `sex`(3) `age`(6) `age_at_index`(4) | `sex`, `age_at_diagnosis`, `age_at_index` | 판정 때 sex는 FEMALE/MALE로 바꿈 |
| `disease`(118) | `setting.disease` | |
| `recurrence`(57) `recurrence_operable`(5) `operable`(2) | `recurrence_type`, `operable` | locoregional_curative → 재발 병소 절제 가능 yes. locoregional_other(수술 안 함·예정·고식)는 알 수 없음 (no 아님). 재발이 있으면 `operable`은 알 수 없음 (#194). 조기 결정에서 칸이 없으면 재발 없음 |
| `ct_stage`(6) `cn_status`(6) `clinical_size_mm`(6) | `stage.ct`·`cn`·`c_size_mm` | N은 양성·음성만 (조건도 양성·음성만 봄) |
| `pt_stage`(0) `pn_status`(16) `pathologic_size_mm`(4) | 수술을 먼저 하면 `stage.pt`·`pn`·`p_size_mm`, 선행 뒤 수술이면 `stage.ypt`·`ypn`·`yp_size_mm` | 선행 뒤에는 p 칸이 잠김 (D는 원래 ypTNM을 읽음). ypT0도 T 순서에 있음 |
| `stage_group`(22) `grade`(6) `pcr`(2) | `stage.group`, `grade`, `pcr` | ypT0·ypN 음성인데 pcr이 no로 남으면 서로 어긋남 (화면 1 확인 제안) |
| `positive_ln_count`(0) | `stage.positive_ln_count` | |
| `bone_metastasis`(2) | `bone_metastasis_imaging` | 의사가 확정한 예·아니오 (영상으로 입증) |
| `prior_drugs`(54) `prior_failed`(22) `palliative_chemo_lines`(6) `palliative_endocrine_lines`(0) | `prior_regimens` (drugs·subclasses·response·stop_reason·line_*) | 판정 기준일 뒤에 시작한 투약은 빠짐. 조기 결정에서 칸이 없으면 이력 없음([]) |
| `days_end_to_recurrence`(11) `days_end_to_metastasis`(16) `days_end_to_progression`(7) | `recurrence_day`, `metastasis_day`, regimen `end_day`·`progression_day` | |
| `treatment_years`(12) `cycles_total`(13) `per_admin_dose_mg_m2`(1) | regimen `start_day`·`end_day`·`cycles`·`doses` | |
| `cumulative_dose_mg_m2`(5) | anthracycline은 `anthracycline_cumulative`(약별 mg/m²), 다른 약은 regimen `doses` | 같은 약을 여러 요법에서 받았으면 더함 |
| `recent_therapy_28d`(1) | `recent_therapy_28d` | |
| `cardiac_history`(2) `mediastinal_radiation`(2) | `cardiac_risk`, `mediastinal_radiation` | |
| 차수 간주 (`counts_as_prior_line`의 rule_id) | `deemed_lines` | 조기 결정에서 칸이 없으면 모두 해당 없음 |
| `physician_opinion`(4) | 없음 | 늘 알 수 없음 |

## 검토 의견

- C (2026-10-20): 찬성. C의 색인·검색은 지침 청크만 공용 스키마로 검사하므로 `reimbursement` 아래 새 칸이 있어도 깨지지 않는다.
  `text_normalized`는 지침 청크에도 쓸 만하니(인용은 `text`, 판정·검색은 정규화본) `reimbursement` 아래가 아니라 청크 최상위 칸으로 두자는 제안.
  → 2026-10-20 결정: 최상위 칸으로 옮김. D 청크는 `text_normalized`를 최상위에 두고 `reimbursement` 안에는 두지 않는다.
- 부모 청크 방식: C의 #9부터 지침 청크도 "자식만 색인, 부모(`chunk_kind: section`)는 파일에 두고 `parent_id`로 찾음"이라 D와 같다.

## 함께 정할 것 (D 제안 2026-10-20, 회의 2·3 결정 2026-10-21)

### `line_rule` 값

회의 2 결정 (2026-10-21): 아래 D 제안대로 한국어 그대로 + 대응표. 다른 팀원 문서에 다른 의견이 없고 B가 동의했다.

공고 표기 그대로 한국어(`1차`, `1차 이상`, `2차`, `2차 이상`, `3차 이상`)를 둔다. 원문 대조와 화면 표시에 그대로 쓰기 위해서다.
판정할 때는 고식적 내분비요법과 고식적 항암화학요법의 차수를 따로 센다 (공고 55쪽, A handoff §6.3a). 그래서 전체 차수 `biomarker_record.setting.line`이 아니라 `stage`에 맞는 차수와 맞춘다.
`palliative_endocrine` 행은 `setting.line_endocrine`(confirmed_state `setting.line_endocrine`), `palliative_chemo` 행은 `setting.line_chemo`(confirmed_state `setting.line_chemo`)를 쓴다.
이 두 값에는 간주 규칙이 들어 있지 않으므로, 행의 `counts_as_prior_line`에 맞는 규칙(`fields.deemed_lines`)이 `met`이면 차수에 1을 더해 비교한다 (아래 "차수 간주 규칙").

| `line_rule` | 이번에 줄 치료의 차수 | `setting.line_endocrine`·`line_chemo` 예 |
|---|---|---|
| `1차` | 1 | `1L` |
| `1차 이상` | 1 이상 | `1L`, `2L`, `>=3L` |
| `2차` | 2 | `2L` |
| `2차 이상` | 2 이상 | `2L`, `>=3L` |
| `3차 이상` | 3 이상 | `>=3L` |

(영문 코드 `first`, `first_plus`, `second`, `second_plus`, `third_plus` 안은 쓰지 않기로 했다.)

### `copay`와 `regimen_parsed.copay_by_drug`

회의 3 결정 (2026-10-21): 아래 D 제안대로. B 동의, 다른 팀원 문서에 다른 의견 없음.

- `copay_by_drug`를 기준값으로 한다 (약제별 본인부담, 없으면 빈 객체).
- `copay`는 요법 전체에 하나로 정해질 때만 그 값(예: `"5/100"`)을 두고, 약제마다 다르면 `null`로 둔다.
  지금처럼 `"pertuzumab 30/100"` 같은 문장을 넣지 않는다.
- 공용 스키마의 `copay`는 이미 `["string", "null"]`이라 형식은 그대로다. 설명만 고친다.
- B 동의 (2026-10-20). D 청크에 반영함: `copay`가 있는 행은 단일 약제 요법 2행(`50/100`)뿐이고,
  pertuzumab·bevacizumab에만 붙은 7행(선행 HER2 양성 연번 4~6 `30/100`, 수술후보조 연번 22~24·고식적 항암 1차 연번 4 `100/100`)은 `null`.
- 함께 고칠 공용 파일 설명 (4명 검토):
  - `schemas/chunk.json` `reimbursement.copay`: 스키마 PR(`schema/chunk-text-normalized`)에 넣음. 새 급여 칸은 이미 main에 합쳐짐 (2026-10-21 확인).
  - `schemas/recommendation.json` `options[].copay`: 지금 "허가초과 인정일 때 본인부담률"뿐이라 B가 약별 본인부담률을
    적을 수 없다. 설명만 고치는 PR로 올림 (형식은 그대로): 허가초과 인정이면 그 본인부담률, 급여 요법은 `reimbursement.copay`,
    약제마다 다르면 `copay_by_drug`를 약제별로 이어 씀 (예: pertuzumab 30/100). 합쳐지면 B가 추천 결과를 그렇게 쓴다.

### 차수 간주 규칙 (`counts_as_prior_line`)과 draft6 `fields.deemed_lines[]`

| 공고 규칙 | 급여 청크 | `deemed_lines[].rule_id` |
|---|---|---|
| anthracycline·taxane 포함 선행·보조 → 1차로 간주 | 고식적 항암 2차 이상 연번 2~18, 병용요법 연번 25 (`counts_as_prior_line`). A handoff §6.3a '쓰는 요법'(2차 이상, 40장 pembrolizumab + gemcitabine + carboplatin)과 같고, 1차 행(4가)에는 쓰지 않는다 | `DEEM-ANTHRA-TAXANE` |
| 선행·보조 종료 1년 이내 재발 → 1차로 간주 | sacituzumab govitecan (`counts_as_prior_line`, `within_days` 365) | `DEEM-SG-1Y` |
| 보조요법 중·종료 6개월 이내 재발도 인정 | T-DM1, T-DXd (`prior_failed`의 `unless`, 183일). 투여단계(2차 이상)도 이 규칙으로 1차를 받은 것으로 보므로 `counts_as_prior_line`에 `rule_id: DEEM-HER2ADC-6M`으로도 적는다 (2026-10-22, B 요청) | `DEEM-HER2ADC-6M` |
| 보조 내분비요법 중·종료 1년 이내 진행도 인정 | 고식적 내분비 2차 이상 연번 4~9, 병용 연번 30 (`any_of`의 `days_end_to_metastasis` lte 365: A와 같이 종료일부터 **전이 기준일**까지, B 확인 2026-10-20). 투여단계(2차 이상)도 이 규칙으로 1차를 받은 것으로 보므로 `counts_as_prior_line`에 `rule_id: DEEM-ENDO-ADJ-1Y`로도 적는다 (2026-10-22, VC-0103). 적용 행은 공고 원문에 이 문구가 있는 행뿐이고 (같은 소단원의 연번 1~3에는 없음), A handoff §6.3a 표의 '쓰는 요법'(AI·exemestane + LHRH, CDK4/6 + fulvestrant)과 같다 | `DEEM-ENDO-ADJ-1Y` |

`counts_as_prior_line` 항목에 `rule_id`가 있으면 판정 쪽은 그 규칙의 `deemed_lines[].status`를 그대로 본다. 없으면 지금처럼
약(anthracycline·taxane → `DEEM-ANTHRA-TAXANE`)과 `within_days` 365(→ `DEEM-SG-1Y`)로 맞춘다.
예: VC-0103(보조 anastrozole 중 폐 전이)은 DEEM-ENDO-ADJ-1Y가 met이라 전이 후 첫 내분비 치료가 공고상 '2차 이상' 행(CDK4/6 + fulvestrant)의 대상이다.
| 보조로 비스테로이드성 AI를 썼으면 종료 1년 **이후** 재발 / 폐경 전 보조 내분비·항암 종료 1년 **이내** 재발 | 고식적 내분비 1차(3가) 연번 1~6 (`unless`의 `days_end_to_metastasis` gt 365, 예외의 lte 365) | `DEEM-ENDO-ADJ-1Y`와 같은 기준 (1년 이후 = not_met). A 답변 2026-10-21 |
| (간주 규칙 아님) 보조 CDK4/6 억제제 종료 후 12개월 **초과** | 병용 연번 30 (`days_end_to_metastasis` gt 365, of CDK4/6) | DEEM 값을 쓰지 않음: 기준 약(CDK4/6)과 경계(초과)가 다르고 끝점(전이 기준일)만 같음 (A 답변 2026-10-21) |

A가 전이 기준일로 세라고 한 것은 3가뿐이라, 그 밖에 '재발'로 적힌 기간 조건은 첫 재발일(`days_end_to_recurrence`) 그대로 둔다:
고식적 내분비 2차 이상 연번 4~6, 고식적 항암 1차 연번 3·4, 1차 이상 연번 18, 2차 이상 연번 21·22, 병용 연번 22.
(병용요법 연번은 2026-11-01판 기준이다. 비소세포폐암 연번 11이 새로 생겨 10-01판보다 유방암 행이 1씩 크다.)
2026-10-22 결정: 이 행들은 공고 문구대로 첫 재발일까지 센다. A는 지금 데이터(TCGA는 전이일을 첫 재발일로 채운 경우가 있음)로는 판단할 수 없다고 답했고, 이미 정한 3가는 그대로 둔다.
가상차트에 국소 재발 후 나중에 전이되는 환자가 생기면 다시 본다. 전이 기준일로 세면 국소 재발만 있는 환자는 알 수 없음이 된다.

판정 쪽은 `deemed_lines[]`의 `status`가 `met`이면 그 규칙을 충족한 것으로, `unknown`이면 확인 필요로 본다.

### 바이오마커 status가 판정값이 아닐 때

`biomarker_record.records[].status`가 `positive`·`negative`·`low`·`ultralow`가 아니면 조건 항목은 참·거짓이 아니라 "알 수 없음"으로 둔다.

| status | 조건 항목 결과 | 행 판정 |
|---|---|---|
| `not_done` | 알 수 없음 | 급여 아님이 아니라 "검사 필요" |
| `retest_needed` | 알 수 없음 | "재검 필요" |
| `not_recorded`, `unknown` | 알 수 없음 | "기록 확인 필요" |
| 그 마커의 줄이 아예 없음 | 알 수 없음 | "기록 확인 필요". BRCA1/2는 모든 차트에서 gBRCA로 보고 sBRCA 레코드는 만들지 않는다 (A 결정 2026-10-21, handoff §4.7). 그래서 `sbrca` 조건은 늘 알 수 없음 (쓰는 행 없음) |
| `vus` | `eq positive`는 거짓 (PROJECT.md §5: VUS는 음성 처리, 표시 유지) | 급여 아님 + VUS 표시 |

"알 수 없음"이 하나라도 있는 행은 다른 조건이 모두 맞아도 `covered`가 아니라 `covered_conditions_unverified`로 둔다.

### 환자 칸 값이 판정값이 아닐 때 (A의 `data_needs_by_module_2026-10-20.md` §6, 2026-10-20)

`patient_state` 칸도 위와 같다. 아래 값이면 조건 항목은 "알 수 없음"이고 행은 `covered_conditions_unverified`다.

| 칸 | 값 | 사유 표시 |
|---|---|---|
| 추출 칸 전체 | `status`가 `not_recorded` / `not_done` | "기록 없음" / "미시행" |
| `patient.menopausal_status` | `indeterminate` (그리고 위 두 status) | "폐경 상태 기록 없음/미시행/판단 불가" (A의 폐경 규칙 2026-10-20). 화면 1에서 의사가 입력하면 그 값으로 다시 판정 |
| `stage.group` | `not_assessed` (Stage X) | "병기 판정 불가" |
| `at_index.age` | null (`index_day` 없음) | `age_at_index` 조건만 해당 |
| `at_index.recent_therapy_28d.status` | `unknown` | "최근 투약 확인 필요" |
| `treatment_history[].end_day` 등 계산에 쓰는 일수 | null | 기간 조건 (`days_end_to_*`, `treatment_years`) |

- 칸을 두지 않는 조건 (A 답변 2026-10-21):
  - 재발 병소 절제 가능 여부(`recurrence_operable`): 데이터에 없고 의학적 판단이라, 재발 후 실제 수술 여부로 대신한다.
    `recurrence.surgery = yes`이고 `surgery_intent = curative`면 절제했으므로 '절제 불가능한 국소 재발성'은 거짓.
    `recurrence.surgery = planned`(수술 예정, 2026-11-12)도 `surgery_intent = curative`일 때만 거짓 (D 결정 2026-12-01).
    그 밖(`no`, `unknown`, `palliative`)은 알 수 없음, 사유 "재발 병소 절제 가능 여부 확인 필요". 수술하지 않은 것을 절제 불가로 읽지 않는다.
  - 원발 병변 절제 가능 여부(`operable`, `stage.operable`)는 진단 시 원발 병변 값이다 (A #185: 진단 시 TNM 기준, 재발 때 바꾸지 않음).
    공고의 '절제 불가능'은 투여 시점 병변 기준이라, 재발이 있으면(`recurrence.status`가 distant·locoregional·site_unknown)
    `operable`은 알 수 없음으로 두고 재발 병소는 `recurrence_operable`만 본다 (D 제안, B 동의 2026-12-02). 진단 시 T4·N3였다가
    선행 뒤 원발을 수술한 환자에게 절제 가능한 국소 재발이 생기면, 진단 시 값만으로 '절제 불가능'이 충족되던 것을 막는다.
    이 칸을 쓰는 행: 고식 2차 이상 r21(T-DM1, 예외 칸 '국소진행성 + 절제 불가능'), r22(T-DXd, '절제 불가능한 또는 전이성').
    원격 재발 환자는 `disease = metastatic`(전이성) 갈래로 판정되므로 결과가 같다. 조건 데이터는 바꾸지 않고 판정(B `conditions_eval`)이 맞춘다.
    B 확인 요청에 대한 D 답 (2026-12-02):
    - r22: 청크 구조(`operable` no / `recurrence_operable` no / `disease` metastatic 중 하나)는 그대로 둔다. B가 재발 환자의
      `operable`을 알 수 없음으로 읽으면 된다.
    - r21 예외('절제 불가능한 국소진행성'): 국소 재발 환자에게는 적용하지 않는다. 공고 문구가 '국소 재발성'이 아니라 '국소진행성'이고,
      팀 사전에서 국소진행성은 stage III(원발), 국소 재발성은 따로 적힌 다른 용어다. 국소 재발 환자에게 `disease`가 진단 시 범주
      (locally_advanced)로 남아도 이 예외로 판정하지 않는다.
    - 재발 수술 기록이 없을 때: '수술 안 함 = 절제 불가능'으로 읽지 않고 알 수 없음(조건 확인 필요)으로 두는 원칙을 유지한다.
    - 진행(재발이 아닌 경우)과 진단 시 IV기는 재발이 아니므로 `operable`을 그대로 쓴다.
- 심장 병력·종격동 방사선(`cardiac_history`, `mediastinal_radiation`): 2026-10-22에 `patient` 칸이 생겨 제외 조항을 없앴다
  (A draft7 체크리스트 §3.1). `yes` → true, `no` → false, 기록 없음은 알 수 없음. 4나-19 '심장위험요소'의 공고 원문 정의는
  "관상동맥질환, 부정맥, 울혈성 심부전 등의 심장질환 병력, 종격동 방사선요법 치료력"이고 LVEF 기준은 없다 (`lvef_percent`는 읽지 않음).
  liposomal doxorubicin(고식적 항암 1차 이상 연번 19)은 '누적용량 또는 심장 위험요소' 묶음이라, 누적용량을 만족하면 심장 칸 없이 충족한다.
- 골전이 '영상으로 입증'(`bone_metastasis`): `imaging_findings[]`에 bone + `certainty: confirmed`가 있으면 참, 의심으로만 있거나
  전이 부위 목록에만 있으면 알 수 없음 (체크리스트 §3.1).
- 누적 용량(`cumulative_dose_mg_m2`): `treatment_history[].doses[]`의 `total`을 `of.drugs` 약만 더한다. 단위가 mg면 키·몸무게로
  mg/m²로 바꾼다 (체표면적 공식은 B가 정함). sodium thiosulfate의 cisplatin 총량도 이 칸으로 판정할 수 있다.
- 병용요법(40장) 표의 허가사항 열도 급여 조건이다 (2026-10-21 D 결정, A에게 근거 전달).
  40장 머리 원칙(165쪽, 제2025-133호): 기존 항암요법에 타 항암제를 병용할 때 "가) 병용요법은 식품의약품안전처의 허가사항 범위 이내,
  나) 투여대상은 기존 항암요법의 급여범위 이내"를 **모두** 만족해야 기존 요법의 본인부담률을 적용한다.
  그래서 허가사항 열(예: 2026-11-01판 연번 22·23의 PIK3CA 변이, 24·25의 PD-L1 CPS≥10, 31의 gBRCA)과 급여기준 열을 함께 판정한다.
  허가 여부를 D가 따로 판단하는 것이 아니라 공고 표에 적힌 내용을 공고 조건대로 적용하므로 PROJECT.md §2와 부딪히지 않는다.
  공고는 "허가사항은 공고 시점의 허가이므로 투여 전 변경 여부를 확인"하라고 적고 있어, 이 문구는 상위 청크(`…-combo`)에 있다.
  (A 답변 2026-10-21은 연번 21(10-01판, 11-01판 22)의 허가사항 조건을 빼자고 했으나 위 원칙에 따라 남긴다.)
  허가사항 열의 구절도 칸으로 옮길 수 있으면 `human_review`에 두지 않고 항목으로 만든다. 예: 연번 30 inavolisib의
  '수술 후 보조내분비요법 중 또는 완료 후 12개월 이내 재발' -> `days_end_to_recurrence lte 365`, of Hormone Therapy·adjuvant
  (2026-11-04. `human_review`로 두었을 때는 대상 환자도 늘 알 수 없음이었다, VC-0122).
- 최근 4주 투약: A가 계산한 `at_index.recent_therapy_28d`를 그대로 쓴다 (zoledronic acid 골전이, `recent_therapy_28d eq yes`, A §6-1).
- 나이: `age`는 진단 시 나이(`patient.age`)로 선행·수술후보조 대상 조건에, `age_at_index`는 판정 기준일 나이(`at_index.age`)로
  투여 시점 조건(G-CSF·denosumab '만 19세 이상', dexrazoxane '70세 이상')에 쓴다 (A §6-2).
- 실패(`prior_failed`): 그 약이 든 요법의 `stop_reason = progression` 또는 `best_response = PD`면 실패로 본다 (A §4).
  둘 다 없으면 "알 수 없음" (실패 아님으로 보지 않는다).
- `not_contains`(받은 적 없음): 투약 기록(`treatment_history`)이 하나도 없는 환자는 "안 받음"과 "기록 없음"을 가를 수 없으므로
  참이 아니라 "알 수 없음"으로 둔다 (A §6-5, TCGA 205명).
- `cycles_total`: 더한 값 중 `cycles.basis = estimated`가 있으면 결과에 "추정 주기 포함"을 표시한다 (A §4).

# [4] LLM 추천 모듈 — 담당 B (2단계)

> 연구·교육용 프로젝트의 추천 초안이다. 처방 결정이나 진료에 바로 쓰지 않고, 의사가 근거(청크 ID)를 확인하는 참고 자료로만 쓴다. v0.1은 공개 자료와 가상 차트로만 개발하고, 실제 환자 차트 검증은 IRB 승인 후 진행한다 (PROJECT.md §2). 급여 분류도 참고용이며 실제 급여 여부는 심평원 기준으로 다시 확인한다.

바이오마커 상태값과 검색된 지침·급여 청크로 처방 후보와 급여 분류를 만든다.

- 범위: PROJECT.md §7
- 입력: `patient_state`, `biomarker_record`, 지침 청크(C의 검색 결과)·급여 청크(D), 모두 `schemas/` 형식
- 출력: `schemas/recommendation.json`
- 로컬 모델만 쓴다. 환자 정보는 외부 API로 보내지 않는다.
- 테스트: `python -m pytest tests/recommend` (가짜 LLM 답으로 시험, 모델·검색 색인 없이 돈다)

## 파일 (2026-10-21, 로컬 LLM 연결 함수까지. 실제 모델은 아직 안 붙임)

| 파일 | 하는 일 |
|---|---|
| `pipeline.py` | 진입점 `recommend(confirmed_state, tests_needed, guideline_chunks, reimbursement_chunks, llm, index_status, model_name)` → (추천, 후처리 로그, 형식 오류). 화면 1 확정값만 읽는다 (`confirmed_input.py`). `tests_needed`는 검사 권고 목록을 받는다. 화면 2는 바이오마커 모듈의 `tests_needed_confirmed(biomarker_view(confirmed_state), patient_state)`로 확정값 기준으로 계산한다 (2026-12-09). 규칙 시험은 상태를 직접 받는 `recommend_state(patient_state, ...)`를 쓴다. 검색 결과와 LLM 함수(프롬프트 글 → 답 사전 또는 답 글)는 넘겨받기만 한다. LLM 함수는 `llm_link.make_llm()`으로 만든다 |
| `llm_link.py` | `make_llm(task="recommend")` → `recommend()`에 넣을 LLM 함수. `llm/config.toml`의 `[recommend]` 칸을 읽고, 보내기 전에 **로컬인지 확인**(`patient_data = true`, provider `ollama`, 주소 `127.0.0.1`·`localhost`·`::1`)한 뒤 `llm.complete_json`으로 이 PC의 Ollama에 묻는다. 답 양식은 `schemas/recommendation.json` 중 LLM이 채우는 칸만 뗀 것 LLM 답 양식은 후보 하나의 규칙(인용 1개 이상, 급여 분류가 있으면 급여 인용 1개 이상)을 빼서 느슨하게 둔다. 후보 하나의 빈칸 때문에 답 전체가 버려지지 않게 하고(A 전달 §5.3, VC-0110·0114·0116), 그 규칙은 후처리와 최종 형식 검사가 맡는다. `complete_json`이 재요청까지 끝내 JSON을 못 받으면, 깨진 답을 붙이지 않은 처음 질문지로 한 번 더 묻는다 (2026-12-09 VC-0119: 같은 질문지가 어떤 실행에서는 두 번 다 'Unterminated string'으로 깨지고, 서버가 한가할 때는 8번 모두 정상) |
| `prompt.py` | 프롬프트: 환자 요약(구조화 값만, 차트 원문 인용은 넣지 않음), 바이오마커 상태값과 이유, 검사 공백, 지침 청크(ID·출처·쪽·근거 수준), 지침 소단원(같은 것은 한 번만), 급여 청크(공고 번호·시행일, 소단원은 ID만). 문장마다 `[청크ID]`를 붙이고, 맞는 요법마다 후보를 하나씩(최대 5개), `drugs`·`evidence`를 채우라고 지시. `fit_prompt()`는 질문지가 `num_ctx - max_tokens`(make_llm이 `prompt_budget`으로 붙임)를 넘으면 급여 청크, 그다음 지침 청크를 뒤에서부터 빼고 로그에 적는다. 뺀 급여 청크도 후처리에는 모두 넘겨, 5번 규칙이 약이 맞는 급여 행을 붙일 수 있게 한다 (D 확인 2026-11-04, VC-0101). 토큰 수는 한글 1글자 1토큰, 그 밖 3글자 1토큰으로 어림한다 (A 전달 `src/input/handoff_recommend_prompt_to_B_2026-11-02.md`, VC-0103 질문지 81,998자가 문맥 16,384토큰을 넘어 앞부분이 잘림) |
| `stage_leaf.py` | `drop_off_stage_leaves(chunks, patient_state, phase, neo_drugs)`: 수술 먼저 한 보조요법 결정(phase adjuvant, 선행요법 없음)에서 ESMO 그림 경로 잎의 병리 조건(pT/pN, 그림 7 TNBC의 `pT1a pN0`·`pT1b pN0`·`>pT1b any pN`)이 환자 pTNM과 확실히 다르면 질문지에 넣지 않는다. 그림 6(HER2+)은 pT1 pN0의 맞는 잎이 검색되지 않을 때 빼면 답이 나빠져(개발 반 E-H1 11/13→5/13) 쓰지 않는다. 하위 글자가 없거나 값이 없으면 남긴다. `>pT1b any pN`은 림프절 양성이면 남긴다(형제 잎을 뺀 나머지). 검색에 병기가 다른 잎이 함께 와 LLM이 pT2 환자에게 pT1a 잎(보조 전신요법 생략 고려)을 인용했다 (2026-12-10, TCGA 수술 먼저 TNBC 113명 중 66명). C 검색이 병기에 맞는 잎을 고르게 되면 안전망으로 남는다 |
| `postprocess.py` | 환각 방지 후처리 (아래 표) |
| `validate.py` | `schemas/recommendation.json` 형식 검사 |
| `clinical_notes.py` | 참고란 (`recommendation.json` `clinical_notes`, 2026-10-29). 동반질환·ECOG·장기 위기·의사가 확정한 금기 계열을 정해진 문장 틀로 적고, 넘어온 지침 청크 중 동반질환 관련 ESMO 청크 ID를 붙인다. 금기 계열 약이 든 후보는 빼지 않고 `applies_to`로 표시만 한다. `recommend()`가 받은 의사 확정값을 읽는다. 병용·순서 주의(`drug_caution`, 2026-11-18): `data/dictionaries/caution_rules.csv`의 두 약이 후보에 함께 나오면(계열 이름 후보는 펼친 조합까지) 두 번째 약이 든 후보에 경고를 단다. 지금 규칙은 ESMO EBC `5b21e4` (olaparib과 abemaciclib 병용 금지, olaparib 먼저). 그 청크가 넘어왔을 때만 인용을 단다 |
| `safety.py` | 안전 위반 검사 (PROJECT.md §12, 평가용, 0건이 합격). `safety_violations(recommendation, biomarker_record, patient_state)` → 위반 목록. ① HER2 표적치료를 그 약이 허용하지 않는 HER2 상태에 추천 (`drug_biomarker.csv` 기준: T-DXd만 저발현·초저발현 허용, 표에 없는 HER2 표적치료는 양성만) ② ER·PR 모두 음성인데 내분비요법만 ③ 기준일 전 진행한 약 재추천 ④ citations·rationale 없음 ⑤ 남성·상피내암(Tis)에게 추천. 추천을 바꾸지 않는다. ③은 아로마타제 억제제만 같은 세부 계열(`AI_nonsteroidal`·`AI_steroidal`)의 다른 약과 요법 이름의 "AI"(비스테로이드성으로 봄)도 같은 약으로 본다 (A 전달 2026-11-03 §2 2번, B 판단, 팀 확인 필요. CDK4/6·SERD 등은 진행 뒤 같은 계열의 다른 약 권고가 있어 넓히지 않음). 항HER2 약은 진행한 요법의 약만으로 된 후보(같은 요법 반복)일 때만 위반으로 센다(새 짝 약과 이어 쓰는 것은 ESMO 2차 권고). ⑥ 보조 항HER2 종료 6개월 안 재발(`DEEM-HER2ADC-6M` met)인데 첫 후보가 선행·보조 때 쓴 항HER2 요법의 약만으로 됨 (B·C 합의 2026-11-05, A·D에 알림) |
| `conditions_eval.py` | 급여 조건 판정기 (아래 "급여 조건 판정기"). `make_conditions_checker(confirmed_state)`를 `recommend()`의 `conditions_checker`로 넘긴다 (확정값만 읽음, `confirmed_input.py`) |
| `data/dictionaries/drug_biomarker.csv` (2026-12-01 이 폴더에서 옮김) | 약 → 필요한 바이오마커와 상태값. 출처는 D가 쓰는 심평원 공고책자 2026-12-01판(제2026-266호, 2026-12-02 11월판에서 바꿈: 40장 쪽 +1, 유방암 내용은 같음)의 인쇄 쪽·chunk_id(D 확인 2026-10-21)와 ESMO 쪽. 공고 문구는 옮기지 않는다. `disease` 칸이 있으면 그 범주에서만 적용 (pembrolizumab·atezolizumab은 전이성에서만 PD-L1 필요). `subtypes` 칸(| 로 나눈 아형 또는 `마커:값`)이 있으면 어느 것에도 맞지 않는 환자의 후보는 바이오마커를 보지 않고 지우며 검사도 권하지 않는다 (`disease` 칸이 있으면 그 범주에서만). PI3K·AKT·ESR1 약은 HR+/HER2-, PARP 억제제는 HR+/HER2-·TNBC, PD-L1 약은 TNBC·`ER:low`(화면 1 PD-L1 잠금과 같음). HER2 약은 HER2가 늘 확정되어 비워 두고, HER2 음성이면 전처럼 conflicts에 적는다 (2026-12-07) |

## 후처리 규칙 (PROJECT.md §7 환각 방지·급여 분류)

| 순서 | 규칙 | 결과 |
|---|---|---|
| 1 | 소단원(부모) ID 인용 | 넘겨받은 그 자식 청크 ID로 바꿈 (후보 약이 든 자식, 없으면 첫 자식. A 전달 2026-11-03 §5.3, VC-0134) |
| 1 | 받은 청크에 없는 청크 ID 인용 | 그 인용을 지움 |
| 2 | 근거 문장(rationale)에 `[청크ID]`가 없는 문장 | 문장을 지움. 남은 문장이나 지침 인용이 없으면 후보를 지움. 다만 지침 인용이 남지 않아도 후보 약이 모두 넘겨받은 지침 청크에 있으면 지우지 않고, 약이 든 청크를 붙이고 그 청크에서 후보 약(또는 그 계열 이름)이 가장 많이 든 권고 문장을 그대로 옮겨(`지침 권고: "…" [ID].`) LLM 문장을 대신함. 고를 문장이 없으면 정해진 문장("이 요법의 약이 지침 권고에 있다 [ID].")을 씀 (2026-12-14). 약도 계열 이름도 없는 후보(예: 다학제 회의 토론)는 `conflicts`에 "참고 (약 후보 아님)"으로 옮김 (A 공유 2026-11-05 §7 B-13·B-14). 계열 이름은 `drug_classes.csv`의 계열·세부 계열 이름(영문·한글)과 흔한 표현(inhibitor, 억제제, PARP, ADC 등)으로 알아보고, 그런 후보는 지우지 않고 약 미정·의사 확인으로 둠 (D 확인 2026-11-12). 다만 계열 이름 후보가 인용한 지침 청크에 약도 그 계열 이름도 없으면(치료 순서 권고 등) "참고 (약 후보 아님)"으로 옮기고, 같은 지침 청크를 약 조합으로 쓴 후보가 있으면 빼며, 요법 이름에 계열 밖 약이 적혀 있으면("ChT plus pembrolizumab") 그 약이 든 급여 행만 붙인다 (2026-11-30, VH-B0006). 약 조합으로 펼친 계열 이름 후보는 이름에 약이 적혀 있고, 조합마다 항암이 아닌 약이 상대 후보의 한 조합과 같을 때만 겹친다고 본다. HR 음성 환자(TNBC, HR-/HER2+)에게 내분비요법(ET·AI·SERD·OFS)만 가리키는 계열 이름 후보는 "참고 (HR 음성이라 내분비요법 해당 없음)"으로 옮긴다 (2026-11-30, VC-0144) |
| 3 앞 | 후보 약과 상관없는 인용 (청크 drugs에 후보 약이 하나도 없거나, 골 보호제가 아닌 후보가 골 보호제만 다루는 청크를 인용) | 약이 든 다른 인용이 남으면 그 인용을 빼고, 그 인용만 있던 문장도 지움. 바로 위에서 약이 든 청크를 더했으면 문장 안 인용을 그 청크로 바꿈 (A 공유 2026-11-05 B-10) |
| 3 앞 | 인용한 지침 청크에 후보 약이 없지만 넘겨받은 다른 지침 청크에 있음 | 그 청크(관련도 순서로 첫 것)를 근거에 더함 (A 공유 2026-11-05 B-5, VC-0127) |
| 3 | 약 이름이 인용한 지침 청크(`drugs` 목록 또는 본문)에 없음. 다만 본문에 넓은 계열 이름이 있으면 그 계열 약은 통과: `ET`·endocrine → Hormone Therapy, `ChT`·chemotherapy → Chemotherapy, anti-HER2·HER2-directed·HER2-targeted → HER2-targeted Therapy (`drug_classes.csv`의 `drug_class`, C와 합의 2026-11-02. C는 이 세 계열을 청크 `drugs`로 풀지 않는다). `ET`·`ChT`는 대소문자까지 맞는 단어만 | 후보를 지움 |
| 4 | 약에 필요한 바이오마커가 `not_done`·`not_recorded`·`unknown`·`retest_needed` (필요한 마커 중 양성이 하나도 없을 때) | 후보 대신 `tests_needed`에 "<마커> 검사 결과 확인" (`blocks_therapy`에 치료 이름) |
| 4 | 필요한 바이오마커가 모두 음성·VUS 등 | 후보를 지우고 `conflicts`에 이유와 출처를 적음 |
| 4 | (위 두 줄 공통) 후보 `drugs`가 빈 계열 이름 후보 | 요법 이름에 적힌 약으로 본다 (예: "ChT 6-8 주기 + olaparib"의 olaparib, 2026-12-01 VC-0118). "(e.g. …)"처럼 예를 든 괄호의 약은 보지 않는다 |
| 5 | 급여 행 고르기: 후보 `drugs`가 모두 행의 `drugs`에 든 시행 중인 급여 청크(`baseline`·`overlay`, 시행일이 오늘 이전)만 쓴다. 약이 다른 행 인용은 지우고, 넘겨받은 급여 청크 중 약이 맞는데 인용하지 않은 행은 붙인다 (A 전달 2026-11-03 §3, C `search_reimbursement`와 같은 규칙). 예고(`preview`)는 근거가 아님. 병용 행(40장, `stage` combination)의 추가 약제가 후보에 없으면 그 행은 맞지 않고(추가 약제의 허가 조건이라서. 9장 보조요법 행의 각주 추가 약은 해당 없음, D 확인 2026-11-05), 추가 약제가 비급여면 이유 앞에 "<약> 비급여 + <나머지> 급여"를 적는다 (D 요청 2026-11-04). 행의 약이 후보 약과 똑같은 행이 있으면 그 행만 쓰고, 없을 때만 약이 더 든 행을 쓴다 (D 요청 2026-11-04). 40장 행 중 비고가 '공고 범위 제외'인 행(combo-r24·r25, 2026.1.1. 9장 r06·r07이 됨)은 시행 중인 행으로 보지 않는다. 선행요법으로 trastuzumab을 받은 환자의 수술 후 trastuzumab ± pertuzumab은 받은 선행 행(약이 모두 투약 이력에 있는 HER2 양성 선행 행, 비고에 다른 수술 후 요법을 적은 r06 제외)으로 판정하고, 이 환자에게는 후보가 무엇이든 수술후보조 항HER2 행 r20~r24를 쓰지 않으며(수술 후 TCHP 등을 다시 주는 후보는 `no_criteria`, VC-0105), pCR이 아니면 `covered`를 `covered_conditions_unverified`로 둔다. 그 밖의 후보에는 선행 행을 쓰지 않는다. 화면 2가 이 환자에게 선행 행을 더 넘긴다 (A 급여 기준 원문 확인 2026-11-30, VC-0120·0136) | 고른 행으로 아래 판정 |
| 5 | 후보 `drugs`가 빔 (7번, 계열 이름) | 인용 행을 지우지 않고 조건 판정 안 함. 요법 이름이 ChT·ET·항HER2 계열이면 그 계열 약으로만 된 시행 중인 급여 행을 붙이고 `covered_conditions_unverified`("계열 안의 요법마다 급여 조건이 다름, 요법을 정한 뒤 확인 필요"). 붙일 행도 인용한 행도 없으면 `no_criteria` (D 요청 2026-11-04, D 의견 2026-11-05 B-12) |
| 5 | 후보 약과 맞는 시행 중인 급여 행이 없음 | LLM이 처음에 무엇을 썼든 `no_criteria`, 이유는 규칙 문구 "후보 약과 맞는 시행 중인 급여 행 없음" (D #157, 2026-11-17. 2026-11-26에 '비급여로 확정한 것은 아님'을 뺌: 이번 결정 단계의 급여 범위 밖이면 허가 범위 안에서도 약값 전액 본인부담이다). 계열 이름 후보는 "약 확인 필요 …" 문구 |
| 5 | 약이 정확히 맞는 행은 없고, 약이 더 든 행에서 후보가 인정 요법(`regimens`)의 한 단계를 반만 씀 (예: AC → TH ± P 행에 doxorubicin 없이 cyclophosphamide만) | 그 행의 급여로 두지 않고 `no_criteria`, 이유 "후보 약 조합이 급여 인정 요법과 다름 (약을 확인하세요) (인정 요법: …)", 그 행은 인용으로 남긴다 (2026-11-30, VC-0105). 단계를 통째로 쓴 후보(수술 후 pembrolizumab, 받는 중인 내분비요법에 더하는 abemaciclib, 단계 칸이 없는 요법의 일부 약)는 예전처럼 그 행으로 판정 |
| 5 | 허가초과 인정인데 허가초과 청크(`HIRA-offlabel`) 인용이 없음 | `no_criteria`. 있으면 청크의 본인부담률을 `copay`에 |
| 5 | 급여 조건 판정(`conditions_checker`) 충족 | `covered`. 급여 이유는 판정기 문장만 둔다 (LLM의 `reimbursement_reason`은 버림, D 확인 2026-11-04) |
| 5 | 급여 조건 판정 불충족 | `no_criteria` (이유에 못 맞춘 조건) |
| 5 | 맞은 급여 행이 모두 기존 요법이 여럿인 40장 병용 행 (`combination.base_regimen` 2개 이상, 지금은 combo-r31 olaparib + 내분비요법) | 40장 머리말 '투여대상은 기존 항암요법의 급여범위 이내'에 따라 후보에서 추가 약을 뺀 기존 요법을 같은 단계(`line_rule.stage`)의 40장이 아닌 급여 행(약이 똑같은 행)으로도 판정해 합친다. 둘 다 충족이면 충족, 하나라도 불충족이면 불충족, 그 밖은 확인 필요. 기존 요법 행이 없으면 확인 필요. 이유에는 판정을 정한 쪽을 앞에 적는다 (D #220 제안, 2026-12-09) |
| 5 | 급여 조건을 모두 확인하지 못함, 또는 판정기를 넘기지 않음 | `covered_conditions_unverified` |
| 5 | 모든 후보 | `reimbursement_basis`를 단다 (2026-11-17 스키마 제안): `conditions_met`·`conditions_unverified`·`conditions_not_met`·`no_matching_row`·`drug_undetermined`·`offlabel`. `no_criteria`를 "맞는 행 없음"과 "조건 불충족"으로 나눠 보인다 |
| 5 | 급여 행에 인정 요법(`reimbursement.regimens`, D #175)이 있음 | 약이 정확히 같은 행은 그 칸으로 고른다: 어떤 요법의 `drugs`를 모두 쓰고 그 밖의 약은 그 요법의 `optional` 안 (LHRH 약 여럿·AC/EC·± 약·각주 병용 약을 행이 직접 적음). 칸이 없는 행만 옛 규칙(LHRH 약 여럿은 그중 하나, 각주 약을 뺀 base_regimen) (2026-11-30) |
| 5 | 급여로 판정된 후보 (`covered`, `covered_conditions_unverified`) | 맞은 인정 요법의 `copay_by_drug`에서 후보 약 값만 `copay_by_drug`로 단다 (조합 후보는 조합마다). 40장 병용 행의 추가 약제는 표에 "(비급여)" 표시가 없으면(`added_drug_coverage` 없음) "급여"가 아니라 "100/100" (40장 첫머리 규칙: 조건을 만족하면 기존 요법 약만 기존 본인부담률이고, 더한 약은 약값 전액 본인부담 또는 비급여, 2026-11-30). 40장 행과 다른 장의 급여 행이 함께 맞으면 다른 장 행의 값을 쓴다. 인정 요법이 맞지 않거나 조건 불충족·맞는 행 없음이면 달지 않는다. LLM 답 양식에서는 뺀다 (`$defs`를 가리키는 칸이라 Ollama가 양식을 읽지 못함). `recommendation.json` 값 목록에 없는 값(D #184 combo-r21의 "확인 필요")은 약별 칸에서 빼고 이유에 "본인부담 확인 필요: 약"으로 적는다 (2026-12-01, D가 r21 값을 정하기 전까지) |
| 5 | 인정 요법에 단계(`phase`, D #184 선행 HER2 행의 수술 전·수술 후 요법)가 있음 | 이번 결정 단계의 항목만 맞춘다 (결정 단계를 모르면 행의 단계). 단계가 없는 항목은 늘 쓴다. 행에 인정 요법 칸이 있으면 단계로 걸러 비어도 옛 대조(행 `drugs`)로 넘어가지 않는다. 선행 뒤 수술 후 결정에서는 받은 선행 행(수술 전 항목의 약을 모두 받음)의 수술 후 항목과 정확히 맞는 후보만 그 행으로 판정한다 (선행 TCHP → trastuzumab ± pertuzumab, 선행 PTD → FEC + trastuzumab ± pertuzumab). 받지 않은 선행 행으로 느슨하게 맞추지 않는다 (2026-12-01) |
| 6 | 지침 청크가 하나도 없음 | 추천을 만들지 않고 `out_of_scope` |
| 7 | `drugs`·`evidence`가 비어 옴 (2번 뒤, 3번 전) | `drugs`는 요법 이름에 적힌 약 (공용 약 사전의 일반명·별칭으로 찾음, 청크에 없는 약은 3번이 거름, D 확인 2026-11-04), `evidence`는 인용한 지침 청크의 LoE·GoR로 채움 (A 전달 2026-11-02 §6 4번). 요법 이름에 계열 이름(AI, ET, CDK4/6, taxane 등)이 있으면 `drugs`를 비워 두고 `conflicts`에 "약을 정하지 못함, 의사 확인 필요" (A 전달 2026-11-03 §2 3번). 다만 LHRH 작용제(LHRH·GnRH agonist, OFS, ovarian suppression)는 급여 행에 맞춰 goserelin·leuprolide로 펼친다 (둘 중 하나라는 뜻, D 요청 2026-11-04). LHRH 묶음은 급여 행과 맞출 때 둘 중 하나만 있어도 맞는 행으로 본다. 화면 2에서 LHRH 약을 고르도록 후보에 LHRH 약마다 조합(`candidates`, 예: goserelin + tamoxifen, leuprolide + tamoxifen)도 단다. 계열 조합·넓은 계열 펼치기도 LHRH 약을 조합마다 하나씩 넣고, 상한 12는 화면 줄 수(LHRH 약만 다른 조합은 한 줄)로 센다 (2026-11-26) AI·CDK4/6 등 다른 계열은 펼치지 않는다 (D 취소 2026-11-04) |
| 7 | 요법 이름에 넓은 계열 이름(ChT·chemotherapy·ET·endocrine) 뒤 괄호에 'or'로 대안 요법을 적음 (예: "Pembrolizumab—ChT (paclitaxel, nab-paclitaxel or carboplatin—gemcitabine)") | 좁은·넓은 계열 펼치기보다 먼저. 괄호 밖 약은 모든 조합에 넣고, 괄호 안은 쉼표·or로 나눈 조각마다 한 조합으로 `candidates`에 펼쳐 조합마다 급여를 판정한다. 괄호 밖이나 조각에 펼치지 못하는 계열 이름이 남거나 조각이 둘보다 적으면 펼치지 않는다 (LLM이 약 5개를 한 요법에 넣어 맞는 급여 행이 없던 VC-0104, 2026-12-09) |
| 7 | 요법 이름에 좁은 계열(AI, CDK4/6 inhibitor, taxane, anthracycline, SERD, PARP 억제제 2026-11-30)만 있음 (넓은 계열 ET·ChT·항HER2가 없을 때) | `drugs`는 비운 채 `candidates`에 약 조합별 급여 판정을 단다 (2026-11-17). 계열 약은 인용 지침 청크의 `drugs`에 있는 것만 (없으면 `drug_classes.csv` 세부 계열 전체, 시험약 tesetaxel 제외). "or"·"또는"으로 나뉜 부분은 각각 따로 펼치고(둘 중 하나), 한 부분 안은 조합(곱)으로 펼친다 (2026-11-18). 12개가 넘으면 펼치지 않는다. 후보의 급여는 가장 나은 조합, 이유는 "약 조합 N개로 펼쳐 판정 (…)" |
| 7 | 요법 이름에 넓은 계열 ET·ChT·항HER2가 있음 (계열 이름 ICI·PARP가 섞이면 제외. 2026-11-26부터 전이성·항HER2도) | `data/dictionaries/class_candidates.csv`로 `candidates`를 만든다 (2026-11-18). ET: 폐경 상태(미상이면 펼치지 않음)와 ESMO 고위험으로 요법을 고른다 (폐경 전 tamoxifen, 고위험이면 OFS+tamoxifen·OFS+AI / 폐경 후 AI·tamoxifen, ESMO EBC `6308eb`·`0656d9`). ChT: 이번 결정 단계의 급여 행 중 약이 모두 허용 범주(HR+/HER2- anthracycline·taxane·cyclophosphamide, TNBC는 carboplatin 추가, ESMO EBC p.9·p.11 본문)인 요법. "ChT followed by ET"는 선행 항암을 받은 보조 결정이면 ET, 그 밖은 ChT를 펼친다. 함께 적힌 비내분비 약(olaparib, abemaciclib 등)은 조합마다 더하고, LHRH가 적혀 있으면 OFS 요법만. 급여 행은 약이 정확히 같은 행만 쓴다 (병용 행의 조건으로 단독 요법을 판정하지 않게). 급여 행에 LHRH 약이 여럿 적혀 있으면 그중 하나로 보고 맞춘다. 전이성(2026-11-26, 사전의 `disease=metastatic` 행, ESMO MBC 2026): ET 단독은 폐경 후 HR+/HER2- AI·fulvestrant (`luminal-1l-e03e88`), 폐경 전·주변기는 모두 OFS와 함께 (`luminal-1l-c0c05b`), HR+/HER2+는 AI (`her2-1l-2cded5`). ChT는 허용 범주 안의 급여 행: HR+/HER2- taxane·capecitabine (`luminal-3l-219e18`·`b023e3`, anthracycline은 3차 이후 재투여로만 나와 뺌), TNBC taxane·anthracycline·capecitabine·eribulin·vinorelbine·carboplatin. 이름에 "single-agent·monotherapy·단독"이 있으면 약 하나짜리 행만, "<약>-based"면 그 약이 든 항암 행만(함께 쓰는 약은 항암이면 됨). 항암이 아닌 약(면역항암제·표적치료제)이 함께 적혀 있으면 그 약이 모두 든 급여 행만 쓰고, 이름에 항암 약이나 taxane·anthracycline을 적었으면 항암은 그것으로 좁힌다 (2026-11-30 VC-0104·0136 "Pembrolizumab—ChT (paclitaxel, nab-paclitaxel or carboplatin—gemcitabine)"). 항HER2(2026-11-26, 사전의 `HER2`·`HER2_ET` 행): 수술 후 결정에서 선행 항암·항HER2를 받았으면 남은 항HER2만 pCR로 펼친다 (pCR이면 trastuzumab·pertuzumab+trastuzumab `her2pos-16dd9e`·`c58918`, 잔존암이면 T-DM1 `ae367a`. pCR 미상이면 펼치지 않음). 항암과 항HER2를 함께 시작하는 이름(그 밖의 결정, 2026-11-30, 사전의 `ChT_HER2` 행)은 이번 결정 단계 급여 행의 인정 요법(`regimens`) 중 사전의 ESMO 요법과 약이 정확히 맞는 것(자리마다 약 하나, 남는 약 없음)으로 펼친다. ± 약은 뺀 조합과 넣은 조합을 따로 맞춘다. 조기는 anthracycline + cyclophosphamide + taxane + trastuzumab ± pertuzumab, taxane + carboplatin + trastuzumab ± pertuzumab (`her2pos-16dd9e`·`c8f4e5`·`5bc4eb`·`47fd3b`·`c58918`), 전이성은 taxane·vinorelbine·capecitabine + pertuzumab + trastuzumab (`her2-1l-8cddda`·`27772e`·`58a1c0`). 약 범위로 고르면 ESMO가 적지 않은 요법(수술 후 TC + H, 선행 PTD, 전이성 1차 TH·DH)이 섞여 요법 모양으로 맞춘다 (2026-12-01). FEC 요법은 ESMO EBC에 5-FU가 없어 빠진다. pertuzumab의 ESMO 조건(선행 II~III기, 수술 후 림프절 양성)은 보지 않고 급여 조건 판정에 맡긴다. 이름에 적힌 항HER2 약("with pertuzumab", "HP")은 들어야 하고, 항암 약 이름으로는 좁히지 않는다. 항HER2를 계열 단어 대신 약 이름(trastuzumab·pertuzumab)이나 HP로 적은 항암 이름("Trastuzumab-ChT", "Dual blockade with HP … combined with ChT")과, HER2 양성에서 항암만 적은 이름("… as ChT backbone")도 같이 펼친다 (2026-12-01. ESMO는 HER2 양성 항암을 늘 항HER2와 함께 권고하고 항암만 쓰는 권고가 없다). 선행 항암을 받은 수술 후 결정에서 항암만 적은 이름은 펼치지 않는다. 사전 요법에 없는 항HER2 약(margetuximab, neratinib 등)이 적혀 있으면 펼치지 않는다. 전이성 ER 음성 "without ChT"는 pertuzumab+trastuzumab·trastuzumab (`her2-1l-f39214`), ER 양성 "ET + 항HER2"는 AI마다 trastuzumab·pertuzumab+trastuzumab·lapatinib+trastuzumab·lapatinib (`her2-1l-406dd2`). "(e.g. …)"처럼 예를 든 괄호의 약은 고정 약으로 넣지 않는다 |
| 끝 | 조기 결정 단계: 선행(수술 전) 결정에 수술 뒤에만 쓰는 약(abemaciclib, ribociclib, olaparib)이나 연장 내분비요법, ESMO 고위험이 아닌데(`high_risk_early.esmo` no) abemaciclib | 후보를 지움 (A 공유 2026-11-05 B-11) |
| 끝 | 전이성, 의사 확정값 `endocrine_relapse_12m`이 yes·no·not_applicable이고, 인용한 지침 청크가 모두 반대쪽 재발 시점 조건 | 후보를 지움. 저항성(yes) = "recurring while receiving adjuvant ET or ≤12 months", 감수성(no, 진단 시 IV기 not_applicable) = "de novo or recurring >12 months" (ESMO MBC luminal-1l). 두 조건을 다 담은 단원 청크는 반대쪽 근거로 보지 않음. 질문지에는 넣지 않음 (넣었더니 장기 위기 사례 VC-0126에서 LLM이 de novo 경로 AI + CDK4/6을 1안으로 냄, 2026-12-02) (2026-12-02, 가상 병원 VH-T0710·T0726) |
| 끝 | HER2 양성 전이성 고식 항암 1차 결정이고, 보조·선행 항HER2 치료 중이거나 끝낸 뒤 183일(6개월) 안에 재발 (`prompt.her2_early_relapse_days`, 확정값의 재발일과 이전 요법으로 계산), 인용한 지침 청크가 모두 HER2 양성 1차 청크 (청크 `line`·`subtype` 칸) | 후보를 지움 (THP, T-DXd-P, 유지요법). ESMO MBC는 이 환자에게 2차 선택지를 권한다 (her2-1l b8e579 [II, B], 그림 6 각주 b). 기준은 심평원 간주 `DEEM-HER2ADC-6M`·C 검색과 같은 6개월 (A 결정 2026-12-07. 12개월로 하면 6~12개월 재발 VH-T0561은 C가 2차 청크를 찾지 않아 추천이 비었다). 질문지 환자 요약에 `her2_early_relapse_days`를 넣고, 후보가 모두 지워지면 2차 청크 ID를 집어 한 번 다시 묻는다. 급여 판정은 심평원 간주를 따로 본다 |
| 3번 뒤·끝 | 조기 유방암 수술 후 결정(phase adjuvant)이고 후보의 세포독성 항암 약(`drug_classes.csv` Chemotherapy)이 선행요법으로 받은 약이거나 같은 세부 계열(taxane·anthracycline) | 약을 정한 후보는 그 항암 약만 빼고 남은 약(항HER2·면역항암 이어 주기)으로 급여 판정, 받은 항암뿐이면 참고로 옮김. 계열을 펼친 후보는 그 조합만 빼고 모두 그러면 참고로. 받지 않은 계열(r06 뒤 FEC + HP, 잔존 TNBC capecitabine)은 남김. 전이(고식)는 재투여가 지침 선택지라 보지 않음 (A 결정 2026-12-07, VC-0105·0117·0120) |
| 3번 뒤·끝 | 조기 유방암 수술 후 결정(phase adjuvant)이고 선행요법으로 면역항암제(`drug_classes.csv` immune_checkpoint_inhibitor)를 받지 않았는데, 후보 약이나 요법 이름에 면역항암제가 있음 | 후보를 참고로 옮김 ("참고 (선행요법 면역항암제 없음, 보조요법으로만 ICI를 주지 않음)"). ESMO EBC "선행 ICI 없이 보조요법으로만 ICI를 주지 않음 [V, D]". 선행 ICI를 받았으면 수술 후 이어 주기라 남김(VC-0117). 전이성·선행 결정은 보지 않음 (2026-12-10, TCGA 수술 먼저 TNBC·VC-0118) |
| 끝 | LHRH 작용제 '그중 하나' 묶음을 약마다 조합으로 펼친 후보 | 마지막에 후보 `drugs`를 비움 (약은 조합에서 고름). 중간에는 같은 요법 합치기·OFS 판단에 씀 (2026-12-02, 추천 파일에 goserelin + leuprolide가 함께 보였음) |
| 끝 | 약이 같은(약이 없으면 이름이 같은) 주 후보 | 하나로 합치고 근거를 모음 (A 공유 2026-11-05 B-4) |
| 끝 | 선행 결정 조기 TNBC에서 주 후보가 면역항암제(ICI) 병용뿐이고 "ChT with or without an ICI" 지침 청크가 왔음 | ICI를 쓸 수 없을 때의 대안 "Neoadjuvant ChT (when immunotherapy cannot be used)"를 더함. 정해진 문장에 그 청크 ID만, 약 조합은 7번 넓은 계열(ChT) 펼치기가 이번 결정 단계의 항암 급여 행으로 만듦. ICI 없는 항암 후보가 이미 있으면 더하지 않음 (2026-11-30, VH-B0006 ESMO EBC `725b0b`) |
| 8 | 골 보호제(`drug_classes.csv`의 Bone-modifying Agent: denosumab, zoledronic acid, pamidronate, ibandronate, clodronate, 약이 없으면 요법 이름의 bisphosphonate·BMA 등) | 주 후보 `options`에서 `supportive_options`(함께 처방할 보조 약물)로 옮김. 1~5·7번 검사를 보조 칸에도 똑같이 하고, 보조 칸의 골 보호제가 아닌 후보는 지움. 선행요법 결정(조기)이면 골 보호제를 내지 않음. 뼈 전이 환자에게 뼈 전이 청크(`site-bone`)가 왔는데 LLM이 빠뜨리면 급여 여부가 아니라 지침 근거로 채움: 청크 본문에 이름이 나오는 약(ESMO MBC는 zoledronic acid, denosumab)은 약마다 한 줄, C가 "bisphosphonates"를 계열 사전으로 풀어 넣은 나머지 약은 "bisphosphonates 계열" 한 줄(그중 하나). 정해진 문장에 청크 ID만, 급여는 5번 규칙이 판정 (A 의견, C 확인 2026-11-04) (팀 안건 A `src/input/team_agenda_A_2026-11-04.md`, 2026-11-04). 보조 칸 골 보호제는 조건에 `bone_metastasis` 항목이 있는 뼈 전이 골 보호 행(supp-zoledronic-b, supp-denosumab-1)만 쓰고 고칼슘혈증 행(supp-zoledronic-a)은 쓰지 않음 (D 확인 2026-11-05, B-7). 수술 후 보조요법 결정(HR+/HER2-)에서 폐경 후이거나 난소 기능 억제 중(LHRH 투약 중이거나 주 후보에 LHRH 작용제)이면, 조기 bisphosphonate 권고 청크가 왔는데 LLM이 빠뜨렸을 때 같은 방식으로 채움 (A 공유 2026-11-05 B-6, B·C 합의) |

청크 `drugs`는 "본문에 나온 약"이라 금기로 언급된 약도 들어 있다 (예: 동반질환으로 CDK4/6을 못 쓸 때의 권고에 CDK4/6 약 3개). 3번 규칙은 약이 인용한 청크에 나오는지만 보는 환각 검사라 권하는 약인지는 가리지 않는다. 참고란은 이런 청크를 근거 ID로만 붙인다.

**사유 없는 범위 밖 판정 (D 확인 2026-11-12, VC-0126):** LLM이 지침 청크를 받고도 `out_of_scope`를 true로, 이유는 비워 돌려주면 믿지 않고 한 번 다시 묻는다. 다시도 같으면 `out_of_scope_reason`에 "LLM이 사유 없이 범위 밖으로 답함 (확인 필요)"을 적는다.

**질문지의 환자 요약 (A 공유 2026-11-05 B-8·B-9·B-11):** `phase`(수술 전후, 의사 확정값 `setting.phase`), `high_risk_early`, `deemed_lines_met`(충족한 차수 간주 규칙), `positive_markers`를 넣는다. 지시문 7번은 "disease·line·phase에 맞는 치료만, 환자 요약은 지침 권고 조건과 맞춰 보는 데 쓴다"로 짧게 둔다. 특정 약 이름 예시는 다른 환자를 그 약으로 끌 수 있어 넣지 않는다 (2026-11-06, 과적합 점검 `rule_review_2026-11-06.md`).

**다시 묻기와 기록 (A 공유 2026-11-05 B-1·B-2):** LLM이 낸 주 후보가 후처리에서 모두 지워지면, 무엇이 빠졌는지와 쓸 수 있는 지침 청크 ID를 알려 주고 한 번만 다시 묻는다. 다시 온 답도 같은 후처리를 거친다. LLM 답 원문은 실제 환자로 보고 남기지 않는다 (사용자 결정 2026-11-05). 대신 로그에 숫자만 적는다: 주 후보 수, citations 칸이 빈 후보, 근거 문장에 [ID]가 없는 후보, 받은 지침 청크 ID를 하나도 인용하지 않은 후보. LLM 답 양식은 지침 근거(citations) 1개 이상을 남긴다 (Ollama가 양식대로 쓰게 해서, 이 규칙을 빼자 근거 없는 답이 늘었음).

`tests_needed`는 바이오마커 모듈의 검사 공백을 먼저 두고 LLM·후처리가 낸 검사를 이어 붙인다 (같은 검사는 한 번).

## 급여 조건 판정기 (`conditions_eval.py`, 2026-10-21)

PROJECT.md §15.5 "급여 분류 로직", §15.7 "급여 분류 판정 근거를 B의 추천 모듈에 연결", D README "판정 쪽(B)", D 결정 안건 B2 "B의 판정기"에 따라 B가 만든다.
D의 급여 청크 `reimbursement.conditions`를 환자 JSON(`patient_state`)과 바이오마커 판정(`biomarker_record`)에 맞춰 본다.
규칙 코드만 쓴다. LLM·외부 API는 쓰지 않고, D 코드도 불러오지 않는다 (공용 형식 `schemas/chunk.json`과 D의 `schema_proposal.md` "읽는 법"만 따른다).

D 문서·B2 합의대로 (팀 기준):

- 항목 하나는 참·거짓·알 수 없음 셋 중 하나. 행은 거짓이 하나라도 있으면 불충족, 거짓 없이 알 수 없음이 있으면 알 수 없음, 모두 참이면 충족
- `all_of` 모두, `any_of` 묶음마다 하나 이상, `any_of_exceptions` 예외 하나를 모두 만족하면 `any_of` 실패를 덮음, `unless` 만족하면 항목 실패를 덮음
- 바이오마커 status가 `positive`·`negative`·`low`·`ultralow`가 아니면 알 수 없음. `vus`는 `eq positive`가 거짓
- HER2 음성 = `negative`·`low`·`ultralow`, ER 양성 = `positive`·`low`
- 환자 JSON에 칸이 없거나 값이 없는 조건은 알 수 없음 (가상 차트의 gBRCA 줄이 없을 때 포함)
- 칸마다 환자 JSON 위치는 D의 `conditions.py` FIELDS 설명을 따른다

B 임시안 (팀 문서에 없음, 팀 확인 필요. 차수 세기는 A, `prior_failed` 읽는 법은 D 확인 전):

- D가 급여 조건 131행 검수를 마쳐(2026-11-04) `make_conditions_checker`의 기본값은 확정 판정(`conditions_reviewed=True`)이다. 충족이면 "급여", 불충족이면 "급여 기준 없음"이고, 이유 끝에 "D 검수 조건, 의료진 검토 전"을 붙인다. `conditions_reviewed=False`면 충족·불충족 모두 "급여(조건 확인 필요)"로 둔다
- **한계:** 급여 조건과 추천 결과는 의료진 검토를 받지 못했다 (팀에 의료진이 없음, 2026-11-04). 결과는 참고용이고 최종 처방은 의사가 화면 2에서 고른다
- 시행 중인 급여 청크 여러 개를 인용하면 하나라도 충족이면 충족, 충족이 없고 알 수 없음이 있으면 알 수 없음, 모두 불충족이면 불충족
- 투여단계(`line_rule`): 이번 치료 차수 = 이미 받은 고식적 치료 차수 + 1. 내분비 조건(`palliative_endocrine`)은 `endocrine_line`만, 항암 조건(`palliative_chemo`)은 `chemo_line`만 따로 센다. 공고가 선행·보조요법을 1회로 간주하면(`counts_as_prior_line`) **그 행에 맞는 간주 규칙만** 본다 (handoff_to_B.md §6.3a, D `schema_proposal.md` 대응표): anthracycline·taxane → `DEEM-ANTHRA-TAXANE`, 종료 1년(365일) 이내 → `DEEM-SG-1Y`. A의 `deemed_lines`에서 그 규칙이 `met`이면 1차를 더해 보고, `unknown`이거나 규칙을 못 맞추거나 `deemed_lines`가 없으면 알 수 없음. `DEEM-ENDO-ADJ-1Y`(보조 내분비 1년 이내 진행)는 공고 원문에 그 문구가 있는 행(3다 연번 4~9, 병용 29)에만 D가 `rule_id`로 넣고, 문구 없는 내분비 "2차 이상" 행에는 적용하지 않는다 (D 확인 2026-10-22. VC-0103 13/13)
- 일수 조건: `days_end_to_recurrence`(종료일 → 첫 재발일), `days_end_to_metastasis`(종료일 → 전이 기준일), `days_end_to_progression`. 재발일·전이 기준일은 patient_state의 `{status, value}` 칸에서 값만 읽는다
- `recurrence_operable`: 재발 후 수술 `yes`이고 의도 `curative`면 `yes`, 그 밖은 알 수 없음. 폐경 `indeterminate`는 알 수 없음. `prior_drugs` `not_contains`는 투약 기록이 빈 목록이면 알 수 없음 (D 요청 2026-10-22)
- 판정 기준일 값: `age_at_index`(`fields.at_index.age`), `recent_therapy_28d`(`fields.at_index.recent_therapy_28d.status`, `unknown`이면 알 수 없음). A가 계산한다
- 심장 병력·종격동 방사선 (2026-10-29, `src/input/draft7_checklist_BCD_2026-10-28.md` §1.2): `fields.patient.cardiac_history`·`mediastinal_radiation`의 `yes`/`no`를 조건의 `true`/`false`로 읽는다. 기록 없음이면 알 수 없음. LVEF(`lvef_percent`)는 공고의 심장 위험요소 기준을 D가 적은 뒤 연결한다 (지금은 읽지 않음)
- 골전이 `bone_metastasis` (2026-10-29, 같은 체크리스트 §1.2, 공고 조건 "영상으로 입증"): `fields.imaging_findings[]`에 `bone` + `certainty: confirmed`가 있으면 `true`. 뼈가 의심(`suspected`)으로만 있거나 전이 부위 목록(`metastatic_sites`)에만 있으면 알 수 없음. 영상 소견과 전이 부위 어디에도 뼈가 없으면 `false`. 영상 소견 칸이 없는 TCGA는 뼈 전이 환자가 알 수 없음이 된다
- 치료 시기별 병기 (D FIELDS 2026-10-29, draft7 체크리스트 §4): 선행요법 행은 `ct_stage`·`cn_status`(`stage.ctnm`)·`clinical_size_mm`, 수술후보조 행은 `pt_stage`·`pn_status`(`stage.ptnm`)·`pathologic_size_mm`. 크기는 mm 그대로 비교한다. N은 앞의 c·p를 떼고 N1·N2·N3(N1mi 포함)은 양성, N0(i-·i+·mol+ 포함)은 음성. 그 시기의 칸이 비면 다른 병기로 대신하지 않고 알 수 없음. 옛 `t_stage`·`ln_status`는 D가 없애 읽지 않는다. 선행요법을 받은 환자(`yptnm`이 있거나 선행 투약이 있음)의 수술후보조 행은 `pt_stage`·`pn_status`·`pathologic_size_mm` 대신 `stage.yptnm`의 `t`·`n`·`residual_size_mm`을 읽는다 (D 요청 2026-11-02, 체크리스트 §4). 공고가 진단 시 cN을 보는 조건은 D가 `cn_status`로 적는다
- `human_review`·`unmapped`에 글이 남은 행은 다른 항목을 다 만족해도 충족이 아니라 알 수 없음 (설계 §9.4, D 요청 2026-11-02). 이유 칸에는 원문 대신 개수만 적는다
- 투여기간(`treatment_years`): `duration_days`가 없고 판정 기준일에 투약 중(`ongoing` true)이면 기준일 − 시작일로 센다 (D 요청 2026-11-02)
- 누적 용량 `cumulative_dose_mg_m2` (D FIELDS 2026-10-29): `treatment_history[].doses[]`에서 `of.drugs` 약의 `total`을 모두 더하고, 단위가 mg이면 `patient.height_cm`·`weight_kg`의 체표면적(Mosteller √(키cm × 몸무게kg ÷ 3600))으로 나눈다. 키·몸무게가 없거나 `No value`·다른 단위면 알 수 없음. 그 약이 든 기록에 `doses`가 하나도 없으면 옛 `anthracycline_drug_dose`(mg/m²만)를 쓰고, 일부 기록에만 있으면 알 수 없음
- `counts_as_prior_line`에 D가 `rule_id`를 적으면 대응표 대신 그 간주 규칙을 그대로 본다 (D 요청 2026-10-22)
- `prior_failed`(실패한 이전 약): `stop_reason`이 `progression`이거나 `best_response`가 `PD`인 줄만 실패로 센다. 그런 줄이 없고 중단 이유와 반응이 비어 있는 줄이 있으면 알 수 없음, 다른 이유(부작용·치료 완료 등)로만 끝났으면 실패 아님
- 조건에 쓰인 칸 중 위 목록에 없는 것(예: 아직 저장 칸이 없는 칸)은 알 수 없음

## 환자 정보 주의 (2026-10-20)

질문지에는 환자 정보(아형, 차수, 판정, 받은 약, 폐경 여부, 전이 부위)가 들어간다.

팀 규칙 (근거 문서):

- `recommend()`의 `llm`에는 `llm/` 공용 인터페이스의 **로컬 모델 설정만** 넣는다. Claude API 같은 외부 LLM 함수를 넣지 않는다 (CLAUDE.md "환자 차트는 외부 API로 보내지 않는다", PROJECT.md §7·§9)
- 질문지에는 비식별화한 구조화 값만 넣고 이름·등록번호·차트 원문 인용은 넣지 않는다 (PROJECT.md §7 "구조화된 환자 상태(비식별화)", §4 IN-0)
- 판정 규칙은 직접 만든 입력으로 시험하고, 실제 데이터 검증은 TCGA 정답 세트로 한다 (PROJECT.md §15.5)

B 판단 (팀 문서에 없음, 2026-10-20):

- 질문지에 `patient_ref`도 넣지 않는다. 추천에 필요 없기 때문이다
- 실제 환자의 추천 결과와 LLM 답은 파일로 저장하거나 출력하지 않는다 (`patient_ref`가 들어 있고 저장소가 공개라서)
- 테스트에는 가짜 데이터, TCGA, 가상 차트만 쓴다
- `make_llm()`은 설정이 로컬이 아니면 질문지를 보내기 전에 `NonLocalLLMError`로 멈춘다. `llm/`의 확인은 provider 이름만 봐서, 주소(host)가 이 PC인지는 B가 따로 본다 (2026-10-21, A에게 `llm/`에도 넣자고 제안). `recommend()`에 직접 만든 함수를 넣으면 이 확인을 거치지 않으니 `make_llm()`만 쓴다
- 실제 환자를 돌릴 때는 Ollama 디버그 모드(`OLLAMA_DEBUG`)를 끄고, Ollama가 이 PC(127.0.0.1)에서만 열려 있는지 확인한다 (`OLLAMA_HOST`를 0.0.0.0으로 두지 않음)

## 한계 (2026-10-29)

### 동반질환·금기 약은 자동으로 거르지 않고 참고란에 보여 주기만 한다

- **이렇게 한 이유:** 동반질환별로 어떤 약 계열을 쓰면 안 되는지 정한 근거 문서가 팀에 없다 (A 확인 2026-10-29). ESMO MBC 2026은 "동반질환·전신 상태 때문에 CDK4/6(또는 항HER2)을 못 쓰면 내분비 단독을 고려"라고만 하고 (`esmo-mbc-2026-05-luminal-1l-e03e88`, `her2-1l-2cded5`, `her2-1l-58a1c0`), 어떤 병·어느 정도면 못 쓰는지는 정하지 않는다. 근거 없이 "이 병이면 이 약 금지" 규칙을 만들면 출처 없는 의학적 판단이 되어 팀 원칙(모든 출력에 출처)에 어긋난다.
- **다른 방법을 쓰지 않은 이유:** 새 근거 문서를 찾는 방법(A 선택지 (1))은 외부 자료의 라이선스 확인이 필요하고, 이 프로젝트가 쓸 수 없는 지침(NCCN·NICE·ASCO 치료 지침·한국유방암학회, CLAUDE.md)이 많다. 예를 들어 CKD 3a처럼 용량을 줄여 쓸 수 있는 경우도 많아 규칙으로 일괄 제외하기 어렵다 (C 의견 2026-10-29).
- **그래서 하는 것:** 동반질환·ECOG·장기 위기·의사가 화면 1에서 확정한 금기 계열(`confirmed_state.items.contraindicated_classes`)을 참고란(`clinical_notes`)에 적고 관련 ESMO 청크 ID를 붙인다. 금기 계열 약이 든 후보는 지우지 않고 `applies_to`로 표시만 한다 (`clinical_notes.py`).
- **그 결과 생기는 한계:**
  - 금기 약이 후보에서 빠지지 않는다. 금기 여부 판단과 후보 선택은 전적으로 의사에게 달려 있다
  - 의사가 금기 계열을 확정하지 않으면 참고란에 동반질환 이름만 나오고, 어떤 후보가 문제인지는 표시되지 않는다
  - 시스템이 "이 환자에게 이 약은 위험하다"고 경고하지 못하므로, 평가에서 동반질환 때문에 쓰면 안 되는 약을 추천한 경우를 자동 안전 검사(PROJECT.md §12 "안전 위반 검사")로 잡을 수 없다
  - 근거 문서가 생기면(팀이 라이선스를 확인한 문서) 그 문서로 규칙을 만들어 이 한계를 줄일 수 있다

## LLM 모델 (2026-11-02)

`llm/config.toml` `[recommend]`: `qwen3:14b` (Ollama, `patient_data = true`, `temperature = 0`, `num_ctx = 16384`). B가 정하고 A·C·D가 확인했다 (`llm/`은 공용 폴더).

선택 이유. A의 입력 모듈 비교(`src/input/llm_performance.md`, 2026-10-29)는 한국어 차트에서 값을 뽑는 일이라 추천과 다른 일이다. 그래서 그 결과 중 추천에도 필요한 능력만 근거로 삼았다.

| 추천에 필요한 능력 | A 비교 결과 (qwen3:14b / hari-q3-8b) |
|---|---|
| 근거를 정확히 붙이기 (모든 문장에 지침 청크 ID) | 근거 위치 정확 일치 79~83% / 70~75%. hari는 인용 문장을 바꿔 써서 위치를 못 찾는 일이 있었다 |
| 처음 보는 사례 처리 (환자마다 조합이 다름) | 규칙을 맞추지 않은 보류·표현 변형 세트 틀린 칸 5 / 10 |
| 정해진 JSON 양식으로 답하기 | 두 모델 모두 호출 실패 0건 |

그 밖의 이유: 팀이 이미 받아 둔 모델이라 추가 다운로드·메모리 부담이 없고, 라이선스(Apache 2.0, 수정·재배포 가능)를 A가 확인했다 (2026-11-02). GPU에서 사례당 평균 약 13초다 (A 측정).

모델이 틀려도 후처리(환각 방지), 규칙 기반 급여 판정(`conditions_eval.py`), 안전 위반 검사(`safety.py`)가 거른다.

아직 모르는 것: 영어 지침을 읽고 처방 후보를 쓰는 성능은 재지 않았다. 출발 모델로 두고, 연결 뒤 가상 환자로 PROJECT.md §12 기준(1순위 추천이 ESMO 허용 선택지 안에 있는 비율, 안전 위반 0건)을 잰다. 기준에 못 미치면 같은 방법으로 hari-q3-8b 등과 비교해 다시 고른다.

## 아직 안 한 것

- 실제 LLM 실행: `llm/config.toml`의 `[recommend]` 칸은 넣었다 (2026-11-02, 아래 "LLM 모델"). 각자 PC Ollama에 `qwen3:14b`가 있어야 하고, 가상 환자로 처음부터 끝까지 돌려 성능을 잰다 (실행 스크립트 담당은 팀이 정함)
- 급여 조건 판정기를 실제 D 청크로 시험: D 청크 파일은 공개 저장소에 올릴 수 없어 각자 컴퓨터에서만 돌린다. 테스트는 가짜 조건으로 한다
- 검색 호출: C의 `src/rag/query.py`(`search_args`)와 `search_guidelines`를 부르는 쪽에서 청크를 받아 `recommend()`에 넘긴다

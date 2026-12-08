# tests/rag/test_query.py
# B의 biomarker_record로 검색 질의와 검색 인자를 만드는 함수(src/rag/query.py)를 본다
import json
from pathlib import Path

from src.rag.query import (TAG_TO_MARKER, build_query, negative_tags, profile_from_record, profile_from_tags,
                           extra_search_args, search_args, site_search_args)

BASE_DIR = Path(__file__).resolve().parents[2]

RECORD = {
    "subtype": "HR+/HER2-",
    "setting": {"disease": "metastatic", "line": "2L"},
    "records": [
        {"marker": "ESR1", "status": "positive", "rag_tags": ["ESR1-mut"]},
        {"marker": "PIK3CA", "status": "negative", "rag_tags": ["PIK3CA-mut"]},
        {"marker": "HER2", "status": "low", "rag_tags": []},
        {"marker": "gBRCA1", "status": "vus", "rag_tags": ["gBRCA"]},
    ],
}


def test_search_args_from_biomarker_record():
    args = search_args(RECORD, query_style="full", metastatic_sites=["bone", "liver"],
                       prior_subclasses=["AI_nonsteroidal"], top_k=3)
    assert args["query_text"] == "ER-positive, HER2-negative MBC second-line ESR1-mutated HER2-low bone metastases after AI"
    assert (args["setting"], args["subtype"], args["line"]) == ("metastatic", "HR+/HER2-", "2L")
    assert args["biomarker_tags"] == ["ESR1-mut"]  # 음성·VUS 레코드의 태그는 넣지 않는다
    assert args["metastatic_sites"] == ["bone", "liver"] and args["top_k"] == 3


def test_unknown_values_and_missing_sites_are_left_out():
    record = {"subtype": "unknown", "setting": {"disease": "early", "line": "unknown"}, "records": []}
    assert build_query(profile_from_record(record, metastatic_sites="[Not Available]")) == "EBC"
    assert search_args(record)["metastatic_sites"] is None


def test_tag_map_matches_chunk_tags_and_biomarker_schema():
    from src.rag.chunk_common import find_biomarker_tags  # noqa: F401  태그 이름의 출처
    schema = json.loads((BASE_DIR / "schemas" / "biomarker_record.json").read_text(encoding="utf-8"))
    markers = set(schema["$defs"]["record"]["properties"]["marker"]["enum"])
    statuses = set(schema["$defs"]["record"]["properties"]["status"]["enum"])
    chunk_tags = {t for path in (BASE_DIR / "data" / "chunks").glob("*.json")
                  for c in json.loads(path.read_text(encoding="utf-8")) for t in c["biomarker_tags"]}
    for tag, marker_status in TAG_TO_MARKER.items():
        marker, status = marker_status.split(":")
        assert marker in markers and status in statuses, tag
    assert chunk_tags - {"Ki-67-high"} <= set(TAG_TO_MARKER)  # 청크에 붙는 태그는 모두 질의로 바꿀 수 있다


def test_profile_from_tags_for_eval_cases():
    profile = profile_from_tags("TNBC", "metastatic", "1L", ["PD-L1+"], metastatic_sites=["brain"])
    assert build_query(profile, style="full") == "TNBC MBC first-line CPS ≥10 brain metastases"


def test_patient_context_separates_otherwise_identical_queries():
    # 같은 아형·병기·차수라도 폐경 상태, pCR, de novo, 이전 치료에 따라 권고가 갈린다
    early = {"subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"}, "records": []}
    assert search_args(early, query_style="full", menopausal_status="premenopausal")["query_text"] == \
        "ER-positive, HER2-negative EBC adjuvant pre- and perimenopausal"
    tnbc = {"subtype": "TNBC", "setting": {"disease": "early", "line": "adjuvant"}, "records": []}
    assert search_args(tnbc, query_style="full", pcr="no")["query_text"] == "TNBC EBC adjuvant residual invasive disease"
    mbc = {"subtype": "HR+/HER2-", "setting": {"disease": "metastatic", "line": "1L"}, "records": []}
    assert search_args(mbc, stage_at_diagnosis="metastatic")["query_text"].endswith("de novo")
    assert "de novo" not in search_args(mbc, stage_at_diagnosis="early")["query_text"]  # 재발 전이
    her2 = {"subtype": "HR-/HER2+", "setting": {"disease": "metastatic", "line": ">=3L"}, "records": []}
    assert search_args(her2, query_style="full", prior_subclasses=["taxane"],
                       prior_classes=["HER2-targeted Therapy"])["query_text"] == \
        "HER2-positive, ER-negative MBC third-line after taxane, HER2-directed therapy"


def test_site_search_args_one_search_per_known_site():
    args = site_search_args(RECORD, metastatic_sites=["bone", "liver", "brain"])
    assert [a["query_text"].split()[0] for a in args] == ["bone", "brain"]  # 간은 부위별 권고가 없다
    assert all(a["line"] is None and a["metastatic_sites"] == ["bone", "liver", "brain"] and a["top_k"] == 3
               for a in args)
    assert site_search_args(RECORD) == []


def test_negative_tags_need_every_marker_behind_the_tag_negative():
    record = {"records": [
        {"marker": "gBRCA1", "status": "negative"}, {"marker": "gBRCA2", "status": "vus"},  # VUS는 음성 처리
        {"marker": "PIK3CA", "status": "negative"}, {"marker": "AKT1", "status": "not_done"},
        {"marker": "PD-L1", "status": "unknown"}, {"marker": "HER2", "status": "negative"},
    ]}
    assert negative_tags(record) == ["gBRCA", "PIK3CA-mut", "HER2-low", "HER2-ultralow"]
    assert negative_tags({"records": [{"marker": "gBRCA1", "status": "negative"}]}) == []  # gBRCA2 모름
    assert search_args(RECORD)["negative_tags"] == ["PIK3CA-mut"]


def test_focused_query_drops_filtered_subtype_and_disease_but_keeps_stage_iii():
    early = {"subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"}, "records": []}
    assert search_args(early, query_style="focused", menopausal_status="premenopausal")["query_text"] == \
        "adjuvant pre- and perimenopausal"
    la = {"subtype": "HR+/HER2-", "setting": {"disease": "locally_advanced", "line": "adjuvant"}, "records": []}
    assert search_args(la, query_style="focused")["query_text"] == "stage III adjuvant"
    assert search_args(RECORD, query_style="focused")["query_text"] == "second-line ESR1-mutated HER2-low"


def test_adaptive_query_keeps_subtype_when_only_line_and_prior_therapy_remain():
    # 기본(adaptive): 구분 정보가 있으면 아형·병기를 빼고, 차수·이전 치료뿐이면 아형·병기를 남긴다
    early = {"subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "adjuvant"}, "records": []}
    assert search_args(early, menopausal_status="postmenopausal")["query_text"] == "adjuvant postmenopausal"
    her2 = {"subtype": "HR-/HER2+", "setting": {"disease": "metastatic", "line": "1L"}, "records": []}
    assert search_args(her2)["query_text"] == "HER2-positive, ER-negative MBC first-line"
    assert search_args(her2, prior_classes=["Chemotherapy"])["query_text"] == \
        "HER2-positive, ER-negative MBC first-line after chemotherapy"
    assert search_args(her2, metastatic_sites=["brain"])["query_text"] == "first-line brain metastases"


def test_extra_search_args_add_de_novo_only_when_metastatic_at_diagnosis_and_now():
    mbc = {"subtype": "HR+/HER2-", "setting": {"disease": "metastatic", "line": "1L"}, "records": []}
    de_novo = extra_search_args(mbc, stage_at_diagnosis="metastatic", metastatic_sites=["bone"])
    assert [a["query_text"].split()[0] for a in de_novo] == ["bone", "newly"]
    assert all(a["line"] is None and a["top_k"] == 3 for a in de_novo)
    assert extra_search_args(mbc, stage_at_diagnosis="early") == []  # 재발 전이는 de novo가 아니다
    early = {"subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "neoadjuvant"}, "records": []}
    assert extra_search_args(early, stage_at_diagnosis="metastatic") == []


def test_extra_search_args_add_bisphosphonate_search_for_hr_positive_adjuvant_only():
    # 조기 HR+/HER2- 수술 뒤 보조 결정이면 비스포스포네이트 권고(hrpos-fca2a7)를 한 번 더 찾는다 (VC-0107, VC-0119)
    from src.rag.query import ADJUVANT_BONE_QUERY
    adj = {"subtype": "HR+/HER2-", "setting": {"disease": "locally_advanced", "line": "adjuvant"}, "records": []}
    got = [a for a in extra_search_args(adj, menopausal_status="premenopausal") if a["query_text"] == ADJUVANT_BONE_QUERY]
    assert len(got) == 1 and got[0]["top_k"] == 1 and got[0]["line"] is None and got[0]["setting"] == "locally_advanced"
    neo = {"subtype": "HR+/HER2-", "setting": {"disease": "early", "line": "neoadjuvant"}, "records": []}
    tnbc = {"subtype": "TNBC", "setting": {"disease": "early", "line": "adjuvant"}, "records": []}
    for record in (neo, tnbc):
        assert all(a["query_text"] != ADJUVANT_BONE_QUERY for a in extra_search_args(record))


def test_luminal_goes_from_confirmed_state_to_search_args():
    # 확정값 molecular_subtype → 검색 인자 luminal (값이 없으면 넘기지 않는다)
    import copy, json
    from pathlib import Path
    from src.rag.retrieve import from_confirmed_state
    path = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "virtual_charts" / "VC-0121" / "expected" / "confirmed_state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["items"].pop("molecular_subtype", None)   # 고정 파일에 값이 생겨도 (B·A가 넣음) '값 없음' 경우를 본다
    record, patient, _ = from_confirmed_state(state)
    assert "luminal" not in search_args(record, **patient)
    for value, want in (("Luminal B(HER2 negative)", "B"), ("Luminal A", "A")):
        s = copy.deepcopy(state)
        s["items"]["molecular_subtype"] = {"scope": "current", "system": value, "confirmed": value, "status": "confirmed"}
        record, patient, _ = from_confirmed_state(s)
        assert search_args(record, **patient)["luminal"] == want


def test_de_novo_counts_as_endocrine_sensitive_for_the_relapse_penalty():
    # 진단 시 IV기는 확정값 endocrine_relapse_12m이 not_applicable이어도 감점에는 no(내분비 감수성)로 넘긴다 (B #191).
    # 질의 문구는 바꾸지 않는다. 재발 전이(stage_at_diagnosis early)의 not_applicable은 그대로 넘기지 않는다
    mbc = {"subtype": "HR+/HER2-", "setting": {"disease": "metastatic", "line": "1L"}, "records": []}
    de_novo = search_args(mbc, stage_at_diagnosis="metastatic", endocrine_relapse_12m="not_applicable")
    assert de_novo["endocrine_relapse_12m"] == "no"
    assert de_novo["query_text"] == search_args(mbc, stage_at_diagnosis="metastatic")["query_text"]
    assert "endocrine_relapse_12m" not in search_args(mbc, stage_at_diagnosis="early", endocrine_relapse_12m="not_applicable")
    assert search_args(mbc, stage_at_diagnosis="metastatic", endocrine_relapse_12m="yes")["endocrine_relapse_12m"] == "yes"

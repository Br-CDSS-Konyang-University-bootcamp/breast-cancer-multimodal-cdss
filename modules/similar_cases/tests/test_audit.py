"""검수 스크립트(scripts/audit_results.py)가 맞는 결과는 통과시키고, 틀린 값은 잡는지 (DB는 레포에 있음)."""
import copy
import importlib.util
import json
from pathlib import Path

import jsonschema
import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sc_audit", HERE / "scripts" / "audit_results.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
mod = audit.load_module()
api = mod._api()
DB = pd.read_csv(mod.DB_DIR / "patients.csv")
VALIDATOR = jsonschema.Draft202012Validator(json.loads(audit.SCHEMA.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    """가상 대응표(VH-TEST1 = HR+/HER2- 첫 환자)로 모듈을 돌린 결과"""
    r = DB[DB.subtype == "HR+/HER2-"].iloc[0]
    vh = {r.pid: "VH-TEST1", DB.pid.iloc[-1]: "VH-TEST2"}
    path = tmp_path_factory.mktemp("map") / "source_map.csv"
    path.write_text("vp_id,dataset,source_id\n" + "".join(f"{v},TCGA-BRCA,{k}\n" for k, v in vh.items()), encoding="utf-8")
    old = mod.SOURCE_MAP
    mod.SOURCE_MAP = path
    patient = {"id": "VH-TEST1", "source": "TCGA", "subtype": "HR+/HER2−", "age": int(r.age), "pt": r.pt, "pn": r.pn}
    res = mod.run(patient, {})
    res["patient_id"] = "VH-TEST1"
    qi = audit.read_query(patient, [])          # 확정 파일 없음 → 환자 정보 칸
    mod.SOURCE_MAP = old
    npz = np.load(mod.DB_DIR / "embeddings.npz", allow_pickle=True)
    emb = res["data"]["query"]["embedding"]
    vecs = dict(zip(npz["pid"], npz[emb]))
    return {"res": res, "vh": vh, "qi": qi, "self": r.pid, "patient": patient, "photo": (vecs[r.pid], vecs)}


def check(case, res, rerun=None, qi=None, photo="case"):
    a = audit.Audit(DB, case["vh"], mod.K, api.OLD_AGE)
    audit.audit_result(a, "VH-TEST1", res, version=api.VERSION, validator=VALIDATOR, qi=qi or case["qi"], rerun=rerun,
                       photo=case["photo"] if photo == "case" else photo)
    return a.rows


def test_fresh_result_passes(case):
    assert check(case, case["res"], rerun=case["res"]) == []


@pytest.mark.parametrize("change, kind", [
    (lambda d: d["neighbors"][0]["clinical"].update(age=d["neighbors"][0]["clinical"]["age"] + 1), "1 원본"),
    (lambda d: d["neighbors"][1]["treatment"].update(adjuvant="olaparib"), "1 원본"),            # 없는 약
    (lambda d: d["neighbors"][2]["outcome"].update(recurrence=not d["neighbors"][2]["outcome"]["recurrence"]), "1 원본"),
    (lambda d: d["neighbors"][0]["outcome"].update(followup_years=99.0), "1 원본"),
    (lambda d: d["neighbors"][0]["treatment"]["timeline"].append(
        {"drug": "olaparib", "group": "other", "start_day": 1, "end_day": 2}), "1 원본"),
    (lambda d: d["query"].update(candidates=d["query"]["candidates"] + 1), "2 숫자"),
    (lambda d: d["summary"].update(recurrence=d["summary"].get("recurrence", 0) + 1), "2 숫자"),
    (lambda d: d["pool_summary"].update(chemo=d["pool_summary"]["chemo"] - 1), "2 숫자"),
    (lambda d: d["group"].update(patients=d["group"]["patients"] + 1), "2 숫자"),
    (lambda d: d["neighbors"][3].update(vh_ref="VH-T9999"), "3 번호"),
    (lambda d: d["neighbors"].__setitem__(1, copy.deepcopy(d["neighbors"][0]) | {"rank": 2}), "3 번호"),   # 같은 환자 두 번
    (lambda d: d.update(version="0.1"), "5 저장"),
    (lambda d: d["query"].update(pt_group="T3+"), "① 조건"),                                  # 환자와 다른 조건으로 찾음
    (lambda d: d["neighbors"].reverse(), "② 순위"),                                           # 순서가 규칙과 다름
    (lambda d: d["neighbors"][0].update(common=["아형 HR+/HER2-"]), "② 순위"),
])
def test_wrong_value_is_caught(case, change, kind):
    res = copy.deepcopy(case["res"])
    change(res["data"])
    rows = check(case, res)
    assert any(r["check"] == kind for r in rows), rows


def test_self_record_is_caught(case):
    """판독 환자 자신의 원래 TCGA 기록이 결과에 들어가면 잡는다 (12/17 VH-T0027 사례)"""
    res = copy.deepcopy(case["res"])
    me = DB.set_index("pid").loc[case["self"]]
    n = copy.deepcopy(res["data"]["neighbors"][0])
    n.update(patient_ref=case["self"], vh_ref="VH-TEST1")
    res["data"]["neighbors"][0] = n
    rows = check(case, res)
    assert any(r["check"] == "3 번호" and "자신" in r["source"] for r in rows)
    assert me.subtype == "HR+/HER2-"


def test_stale_result_is_caught(case):
    """지금 다시 찾은 결과와 다르면 잡는다"""
    other = copy.deepcopy(case["res"])
    other["data"]["neighbors"] = other["data"]["neighbors"][::-1]
    rows = check(case, case["res"], rerun=other)
    assert any("지금과 다름" in r["where"] for r in rows)


def test_drug_names_split_undated_part():
    assert audit._drug_names("cyclophosphamide + docetaxel (날짜 없음: anastrozole)") == ["cyclophosphamide", "docetaxel", "anastrozole"]
    assert audit._drug_names("doxorubicin+cyclophosphamide → paclitaxel") == ["doxorubicin+cyclophosphamide", "paclitaxel"]
    assert audit._drug_names("기록 없음") == []


def test_query_contradiction_needs_review(case):
    """차트 안에서 '림프절 양성'인데 양성 수가 0개(→ N0)면 사람이 볼 곳으로 표시"""
    rows = check(case, case["res"], qi={**case["qi"], "node": "N+", "pn_group": "N0"})
    assert any(r["check"] == "① 조건" and r["level"] == "확인 필요" for r in rows)


def test_query_vs_original_record(case):
    """가상 병원 차트 값과 원래 TCGA 기록이 다르면 잡는다 (대응표로 찾음)"""
    rows = check(case, case["res"], qi={**case["qi"], "age": case["qi"]["age"] + 7})
    assert any(r["check"] == "① 조건" and "원래 TCGA" in r["where"] and r["level"] == "틀림" for r in rows)


@pytest.fixture(scope="module")
def photo_case(case):
    """사진으로 찾은 결과: DB 환자 한 명의 사진 특징을 질문 사진으로 씀"""
    adb = api.load(mod.DB_DIR)
    emb = adb.default_embedding()
    i = int(adb.pts.index[adb.pts.pid == case["self"]][0])
    qvec = adb.emb[emb][i]
    qi = case["qi"]
    q = {"patient_ref": "VH-TEST1", "subtype": qi["subtype"], "pt_group": qi["pt_group"], "pn_group": qi["pn_group"], "age": qi["age"]}
    data = api.find_similar(adb, q, qvec, mod.K, emb, exclude_pids=[case["self"]])
    for n in data["neighbors"]:
        n["vh_ref"] = case["vh"].get(n["patient_ref"])
    s = data["summary"]
    res = {"patient_id": "VH-TEST1", "data": data,
           "summary": f"x {data['query']['candidates']}명 중 {s['neighbors']}명 · 재발 {s.get('recurrence', 0)}명"}
    return res, (qvec, dict(zip(adb.pts.pid, adb.emb[emb])))


def test_photo_order_passes_and_catches(case, photo_case):
    res, photo = photo_case
    assert res["data"]["query"]["embedding"]
    assert check(case, res, photo=photo) == []
    bad = copy.deepcopy(res)
    bad["data"]["neighbors"][0]["similarity"] += 0.05
    assert any(r["check"] == "② 순위" and "유사도" in r["where"] for r in check(case, bad, photo=photo))
    swapped = copy.deepcopy(res)
    ns = swapped["data"]["neighbors"]
    ns[0], ns[1] = ns[1], ns[0]
    ns[0]["rank"], ns[1]["rank"] = 1, 2
    assert any(r["check"] == "② 순위" and r["where"] == "순서" for r in check(case, swapped, photo=photo))
    # 사진 파일이 없으면 지어내지 않고 '확인 못함'
    assert any(r["level"] == "확인 못함" for r in check(case, res, photo=None))


def test_map_audit(tmp_path):
    """③ 대응표: 중복 · 빠짐 · 차트 없는 번호 · 짝 틀림 · pN만 다름"""
    rows = DB[DB.subtype == "HR+/HER2-"].head(4)
    charts = tmp_path / "charts"
    for i, r in enumerate(rows.itertuples(), 1):
        d = charts / f"VH-T900{i}" / "expected"
        d.mkdir(parents=True)
        items = {"subtype": r.subtype, "age_at_index": int(r.age) + (9 if i == 2 else 0), "stage.t": r.pt,
                 "stage.positive_ln_count": {"N0": 0, "N1": 2, "N2+": 5}.get(r.pn_group)}
        if i == 3:
            items["stage.positive_ln_count"] = 0 if r.pn_group != "N0" else 2       # pN만 다름
        (d / "confirmed_state.json").write_text(json.dumps({"items": {k: {"confirmed": v} for k, v in items.items()}}), encoding="utf-8")
    p = rows.pid.tolist()
    m = tmp_path / "map.csv"
    m.write_text("vp_id,dataset,source_id\n" + "".join(f"{v},TCGA-BRCA,{s}\n" for v, s in [
        ("VH-T9001", p[0]), ("VH-T9002", p[1]), ("VH-T9003", p[2]), ("VH-T9003", p[3]), ("VH-T9999", p[3])]), encoding="utf-8")
    a = audit.Audit(DB, {}, mod.K, api.OLD_AGE)
    assert audit.audit_map(a, m, [charts]) == 5
    got = {(r["patient"], r["where"].split(" (")[0], r["level"]) for r in a.rows}
    assert ("VH-T9003", "VH 번호 중복", "틀림") in got
    assert (p[3], "TCGA 번호 중복", "틀림") in got
    assert ("VH-T9004", "표에 없음", "빠짐") in got
    assert ("VH-T9999", "차트 없는 번호", "확인 필요") in got
    assert ("VH-T9002", f"짝 {p[1]} age", "틀림") in got
    assert ("VH-T9003", f"짝 {p[2]} pn_group", "확인 필요") in got
    assert not any(r["patient"] == "VH-T9001" for r in a.rows)


def test_map_audit_uses_tcga_clinical_and_dx_age(tmp_path):
    """검색 DB에 없는 짝은 TCGA 원본 임상표로, 나이는 진단 때 나이로 비교"""
    charts = tmp_path / "charts"
    d = charts / "VH-T9101" / "expected"
    d.mkdir(parents=True)
    items = {"subtype": "HR+/HER2-", "age_at_index": 61, "stage.t": "T2", "stage.positive_ln_count": 0}
    (d / "confirmed_state.json").write_text(json.dumps({"items": {k: {"confirmed": v} for k, v in items.items()}}), encoding="utf-8")
    m = tmp_path / "map.csv"
    m.write_text("vp_id,dataset,source_id\nVH-T9101,TCGA-BRCA,TCGA-ZZ-0001\n", encoding="utf-8")
    a = audit.Audit(DB, {}, mod.K, api.OLD_AGE)
    a.dx_age = {"VH-T9101": 60}                 # 차트 기준일 나이 61, 진단 때 60
    audit.audit_map(a, m, [charts], {"TCGA-ZZ-0001": {"age": 60, "pt_group": "T2", "pn_group": "N0"}})
    assert a.rows == []
    a = audit.Audit(DB, {}, mod.K, api.OLD_AGE)
    audit.audit_map(a, m, [charts], {"TCGA-ZZ-0001": {"age": 70, "pt_group": "T2", "pn_group": "N0"}})
    assert any(r["level"] == "틀림" and "age" in r["where"] for r in a.rows)

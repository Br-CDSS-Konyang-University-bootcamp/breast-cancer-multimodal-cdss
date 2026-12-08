"""모든 모듈이 modules/README.md의 약속을 지키는지."""
import pytest

from server import patients, registry

MODULES = registry.load_all()
PATIENTS = patients.list_patients()


FAKE_REC = {  # mini 화면 2 결과와 같은 모양 (LLM · Qdrant 없이 시험)
    "recommendation": {"model": "fake", "options": [], "supportive_options": [{"therapy": "Denosumab"}],
                       "tests_needed": [], "out_of_scope_reason": None},
    "ranked": [{"therapy": "Elacestrant", "drugs": ["elacestrant"], "evidence": "LoE I, GoR A",
                "reimbursement": "no_criteria", "reimbursement_reason": "", "citations": ["c1"]}],
    "shown": 5, "schema_errors": [], "seconds": 1,
}


@pytest.fixture(autouse=True)
def tmp_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(MODULES["prescription"], "recommend", lambda ref, confirmed, ps: FAKE_REC)


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_module_info(module_id):
    info = MODULES[module_id].MODULE
    assert all(key in info for key in registry.REQUIRED)
    assert info["id"] == module_id
    assert info["kind"] in {"predict", "recommend", "report"}
    assert info["stage"] is None or isinstance(info["stage"], str)


@pytest.mark.parametrize("module_id", registry.ORDER)
@pytest.mark.parametrize("patient", PATIENTS, ids=[p["id"] for p in PATIENTS])
def test_check_and_run(module_id, patient):
    reason = MODULES[module_id].check(patient)
    assert reason is None or (isinstance(reason, str) and reason)
    if reason:
        with pytest.raises(registry.NotRunnable):
            registry.run(MODULES, module_id, patient)
        return
    record = registry.run(MODULES, module_id, patient)
    assert record["module"] == module_id and record["patient_id"] == patient["id"]
    assert isinstance(record["summary"], str) and isinstance(record["data"], dict)
    assert registry.results(patient["id"])[module_id] == record


def test_report_reads_earlier_results():
    patient = patients.get("BC-0427")
    registry.run(MODULES, "lymph_node", patient)
    report = registry.run(MODULES, "report", patient)
    assert list(report["data"]["module_summaries"]) == ["lymph_node"]


def test_neoadjuvant_disables_recurrence():
    patient = next(p for p in PATIENTS if p["neoadjuvant"])
    listed = {m["id"]: m for m in registry.listing(MODULES, patient)}
    assert listed["recurrence"]["disabled_reason"] == "선행항암 · 비활성"


def test_prescription_reads_mini_chart():
    rx = MODULES["prescription"]
    assert rx.check(patients.get("BC-0427")) == "확정 상태 없음 · 비활성"   # 차트 없는 샘플 환자
    assert rx.case_dir(patients.get("VC-0101")).parent.name == "VC-0101"
    record = registry.run(MODULES, "prescription", patients.get("VC-0101"))
    assert record["summary"] == "처방 후보 1안 · 1안 Elacestrant"
    assert record["data"]["options"][0]["rank"] == 1
    assert record["data"]["supportive_options"] == ["Denosumab"]


def test_bad_patient_id_rejected():
    with pytest.raises(ValueError):
        registry.results("../etc")

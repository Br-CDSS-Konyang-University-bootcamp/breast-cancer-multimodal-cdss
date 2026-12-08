"""모든 모듈이 modules/README.md의 약속을 지키는지."""
import pytest

from server import patients, registry

MODULES = registry.load_all()
PATIENTS = patients.list_patients()


@pytest.fixture(autouse=True)
def tmp_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "RUNS_DIR", tmp_path / "runs")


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


def test_bad_patient_id_rejected():
    with pytest.raises(ValueError):
        registry.results("../etc")

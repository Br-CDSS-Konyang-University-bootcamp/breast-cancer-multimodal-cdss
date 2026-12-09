"""모든 모듈이 modules/README.md의 약속을 지키는지."""
import pytest

from server import patients, registry

MODULES = registry.load_all()
PATIENTS = patients.list_patients()
# 출처(TCGA · TCGA 재발 · BCNB)마다 첫 환자만 모든 모듈에 돌려 본다 (BCNB는 각자 컴퓨터에 있을 때만)
SAMPLES = list({p["source"]: p for p in reversed(PATIENTS)}.values())


import json


@pytest.fixture(autouse=True)
def tmp_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "RUNS_DIR", tmp_path / "runs")
    # 처방: 진짜 mini 화면 서버를 띄우지 않고, mini 저장 파일은 빈 임시 폴더에서 읽는다
    rx = MODULES["prescription"]
    monkeypatch.setattr(rx, "ensure_screen", lambda: "http://127.0.0.1:8511")
    for name in ("CONFIRMED_DIR", "REC_DIR", "DECISION_DIR"):
        monkeypatch.setattr(rx, name, tmp_path / name)


@pytest.mark.parametrize("module_id", registry.ORDER)
def test_module_info(module_id):
    info = MODULES[module_id].MODULE
    assert all(key in info for key in registry.REQUIRED)
    assert info["id"] == module_id
    assert info["kind"] in {"predict", "recommend", "report"}
    assert info["stage"] is None or isinstance(info["stage"], str)


@pytest.mark.parametrize("module_id", registry.ORDER)
@pytest.mark.parametrize("patient", SAMPLES, ids=[p["id"] for p in SAMPLES])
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


def test_virtual_hospital_patients():
    assert len(PATIENTS) >= 692 + 23                      # TCGA 수술 후 + 재발 장면 (리포지토리에 있음)
    assert len({p["id"] for p in PATIENTS}) == len(PATIENTS)
    recur = patients.get("VH-T0043-R")                    # 재발 장면: ID와 차트 폴더 이름이 다름
    assert recur["chart_ref"] == "VH-T0043" and recur["stage"] == "전이"
    assert all(MODULES["prescription"].check(p) is None for p in SAMPLES)


def bcnb_like(patient):
    """BCNB(생검 단계) 가상 환자 모양 (BCNB 차트는 git 밖이라 TCGA 환자 칸을 바꿔 만들어 씀)"""
    return dict(patient, id="VH-B9999", chart_ref="VH-B9999", source="BCNB", stage="S2", stage_label="진단 · 생검")


def test_report_reads_earlier_results():
    patient = bcnb_like(PATIENTS[0])
    registry.run(MODULES, "lymph_node", patient)
    report = registry.run(MODULES, "report", patient)
    assert list(report["data"]["module_summaries"]) == ["lymph_node"]


def test_lymph_node_only_for_bcnb():
    tcga = patients.get("VH-T0001")
    listed = {m["id"]: m for m in registry.listing(MODULES, tcga)}
    assert listed["lymph_node"]["disabled_reason"] == "생검 단계(BCNB) 환자만"
    assert MODULES["lymph_node"].check(bcnb_like(tcga)) is None


def test_neoadjuvant_disables_recurrence():
    patient = dict(PATIENTS[0], neoadjuvant=True)
    listed = {m["id"]: m for m in registry.listing(MODULES, patient)}
    assert listed["recurrence"]["disabled_reason"] == "선행항암 · 비활성"


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def test_prescription_follows_mini_screens():
    rx = MODULES["prescription"]
    patient = patients.get("VH-T0043-R")
    assert rx.check({"id": "NO-CHART"}) == "mini 차트 없음 · 비활성"
    assert rx.check(patient) is None

    record = registry.run(MODULES, "prescription", patient)   # 화면 1 확정 전
    assert record["summary"] == "화면 1 확정 전"
    assert record["data"]["screen_url"] == "http://127.0.0.1:8511/?case=VH-T0043-R"

    write(rx.CONFIRMED_DIR / "VH-T0043-R" / "v1.json", {})            # 화면 1 확정
    assert registry.run(MODULES, "prescription", patient)["summary"] == "v1 확정 · 추천 전 (화면 2에서 만듦)"

    write(rx.REC_DIR / "VH-T0043-R" / "c1.json", {                     # 화면 2 추천
        "recommendation": {"model": "fake", "out_of_scope_reason": None}, "shown": 5,
        "ranked": [{"therapy": "Elacestrant", "evidence": "LoE I, GoR A", "reimbursement": "no_criteria"}]})
    assert registry.run(MODULES, "prescription", patient)["summary"] == "v1 확정 · 처방 후보 1안 · 1안 Elacestrant"

    write(rx.DECISION_DIR / "VH-T0043-R" / "v1.json", {                # 화면 2 의사 선택
        "confirmed_state_ref": {"version": 1, "confirmed_at": "x"}, "action": "prescribe",
        "therapy": "Elacestrant", "selected_rank": 1, "decided_at": "x"})
    assert registry.run(MODULES, "prescription", patient)["summary"] == "v1 확정 · 의사 선택: Elacestrant"


def test_bad_patient_id_rejected():
    with pytest.raises(ValueError):
        registry.results("../etc")


def test_run_passes_inputs_only_when_given():
    """화면이 준 추가 입력(ctx.run({...}))은 세 번째 인자로, 없으면 예전처럼 두 인자로 부른다."""
    from types import SimpleNamespace

    calls = []
    old = SimpleNamespace(check=lambda p: None, run=lambda p, r: calls.append("old") or {"summary": "", "data": {}})
    new = SimpleNamespace(check=lambda p: None, run=lambda p, r, i=None: calls.append(i) or {"summary": "", "data": {}})
    patient = {"id": "VH-T0001"}
    registry.run({"old": old}, "old", patient)
    registry.run({"new": new}, "new", patient, {"slide": "a.svs"})
    assert calls == ["old", {"slide": "a.svs"}]
    with pytest.raises(TypeError):
        registry.run({"new": new}, "new", patient, ["not", "dict"])

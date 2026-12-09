"""서버 API와 화면 파일 주소."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from server import app, patients, registry


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "RUNS_DIR", tmp_path / "runs")
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(registry.load_all()))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def call(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.headers.get("Content-Type"), res.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type"), e.read()


def test_static_files(base):
    status, ctype, body = call(base + "/")
    assert status == 200 and ctype.startswith("text/html") and b"shell.js" in body
    status, ctype, _ = call(base + "/shared/shell.js")
    assert status == 200 and ctype.startswith("text/javascript")
    assert call(base + "/../server/app.py")[0] == 404
    assert call(base + "/%2e%2e/server/app.py")[0] == 404


def test_api_flow(base, monkeypatch):
    listed = json.loads(call(base + "/api/patients")[2])
    first = listed[0]["id"]
    modules = json.loads(call(f"{base}/api/modules?patient={first}")[2])
    assert [m["id"] for m in modules] == list(registry.ORDER)

    # 림프절 전이 예측은 BCNB(생검 단계) 환자만 켜진다. BCNB 차트는 git 밖이라 TCGA 환자 칸을 바꿔 만들어 씀
    bcnb = dict(patients.get("VH-T0001"), id="VH-B9999", chart_ref="VH-B9999", source="BCNB", stage="S2")
    real_get = patients.get
    monkeypatch.setattr(patients, "get", lambda pid: bcnb if pid == bcnb["id"] else real_get(pid))
    pid = bcnb["id"]

    status, _, body = call(f"{base}/api/modules/lymph_node/run", {"patient_id": pid})
    assert status == 200 and json.loads(body)["module"] == "lymph_node"
    results = json.loads(call(f"{base}/api/results?patient={pid}")[2])
    assert list(results) == ["lymph_node"]


def test_api_errors(base, monkeypatch):
    assert call(f"{base}/api/modules?patient=NOPE")[0] == 404
    assert call(f"{base}/api/modules/nope/run", {"patient_id": "VH-T0001"})[0] == 404
    status, _, body = call(f"{base}/api/modules/lymph_node/run", {"patient_id": "VH-T0001"})   # TCGA 환자
    assert status == 409 and "BCNB" in json.loads(body)["error"]
    neo = dict(patients.get("VH-T0001"), neoadjuvant=True)          # 선행항암 환자 (BCNB는 git 밖이라 만들어 씀)
    monkeypatch.setattr(patients, "get", lambda pid: neo if pid == neo["id"] else None)
    status, _, body = call(f"{base}/api/modules/recurrence/run", {"patient_id": neo["id"]})
    assert status == 409 and "선행항암" in json.loads(body)["error"]


def test_upload(base, tmp_path):
    req = urllib.request.Request(f"{base}/api/upload?patient=VH-T0001&name=..%2F..%2Fa%20b.svs", data=b"x" * 3000000, method="POST")
    with urllib.request.urlopen(req) as res:
        path = json.loads(res.read())["path"]
    assert path.endswith("a_b.svs") and (tmp_path / "runs" / "VH-T0001" / "uploads" / "a_b.svs").stat().st_size == 3000000
    bad = urllib.request.Request(f"{base}/api/upload?patient=VH-T0001&name=noext", data=b"x", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(bad)
    assert e.value.code == 400
    assert call(f"{base}/api/upload?patient=NOPE&name=a.svs", {})[0] == 404

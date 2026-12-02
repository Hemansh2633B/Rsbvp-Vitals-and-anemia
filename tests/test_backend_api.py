"""Phase 11: backend API tests (TestClient) — endpoints, session lifecycle,
failure conditions. No camera required: inference uses a synthetic probe;
session start that opens a real camera is exercised where a camera exists
and gracefully rejected where it does not."""
import sys

sys.path.insert(0, "gui")
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

import gui.backend.main as m  # noqa: E402

client = TestClient(m.app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_config_snapshot():
    r = client.get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert "rsbvp_reference" in body
    assert "rsbvp_toolbox_adapter" in body
    assert body["rsbvp_reference"]["available"] is True


def test_engine_methods_reference():
    r = client.get("/api/engine/methods?engine=rsbvp_reference")
    assert r.status_code == 200
    body = r.json()
    assert body["engine"] == "rsbvp_reference"
    assert "POS" in body["algorithms"]
    assert "CHROM" in body["algorithms"]
    assert body["available"] is True


def test_engine_methods_toolbox_adapter():
    r = client.get("/api/engine/methods?engine=rsbvp_toolbox_adapter")
    assert r.status_code == 200
    body = r.json()
    assert body["engine"] == "rsbvp_toolbox_adapter"
    assert "POS" in body["algorithms"]
    assert "DeepPhys" in body["algorithms"]


def test_engine_methods_unknown_404():
    r = client.get("/api/engine/methods?engine=nope")
    assert r.status_code == 404


def test_inference_synthetic_probe():
    r = client.post("/api/inference?algorithm=POS")
    assert r.status_code == 200
    body = r.json()
    assert body["algorithm"] == "POS"
    assert body["engine"] == "rsbvp_reference"
    assert body["windows_total"] > 0
    assert body["windows_with_measurement"] >= 0
    assert body["windows_rejected"] >= 0
    assert isinstance(body["errors"], list)
    assert isinstance(body["records"], list)
    for rec in body["records"]:
        # missing != zero: measurement_available matches bpm presence
        assert rec["measurement_available"] == (rec["estimated_hr_bpm"] is not None)
        assert rec["session_id"] == "probe"
        assert rec["engine"] == "rsbvp_reference"


def test_inference_invalid_algorithm():
    r = client.post("/api/inference?algorithm=NOT_A_METHOD")
    assert r.status_code == 200  # route-level, error in body
    body = r.json()
    assert body["windows_total"] == 0
    assert len(body["errors"]) > 0


def test_session_stop_missing_404():
    r = client.post("/api/session/stop?session_id=does-not-exist")
    assert r.status_code == 404


def test_session_status_missing_404():
    r = client.get("/api/session/status?session_id=does-not-exist")
    assert r.status_code == 404


def test_results_missing_404():
    r = client.get("/api/results?session_id=does-not-exist")
    assert r.status_code == 404


def test_session_lifecycle_start_stop():
    """Start + stop a session. Camera open may fail headless (no camera);
    either outcome is acceptable as long as the endpoint responds sanely."""
    r = client.post("/api/session/start?camera_index=0")
    assert r.status_code in (200, 503)
    if r.status_code == 200:
        sid = r.json()["session_id"]
        # status
        rs = client.get(f"/api/session/status?session_id={sid}")
        assert rs.status_code == 200
        st = rs.json()
        assert st["session_id"] == sid
        assert "camera" in st
        assert "face_tracking" in st
        assert "roi" in st
        # stop
        rt = client.post(f"/api/session/stop?session_id={sid}")
        assert rt.status_code == 200
        assert rt.json()["stopped"] is True
        # already stopped -> 404
        rt2 = client.post(f"/api/session/stop?session_id={sid}")
        assert rt2.status_code == 404
    else:
        # 503 = no camera available in this environment; acceptable
        assert "camera" in r.json()["detail"].lower() or "open" in r.json()["detail"].lower()


def test_benchmark_on_fixture():
    r = client.post("/api/research/benchmark?algorithm=POS&backend=rsbvp_native")
    assert r.status_code == 200
    body = r.json()
    assert body["algorithm"] == "POS"
    assert body["backend"] == "rsbvp_native"
    assert body["availability"]["windows_total"] > 0
    assert body["availability"]["windows_with_estimate"] >= 0


def test_benchmark_unknown_backend_400():
    r = client.post("/api/research/benchmark?algorithm=POS&backend=nope")
    assert r.status_code == 400


def test_anemia_independent():
    r = client.post("/api/anemia/analyze")
    assert r.status_code == 200
    body = r.json()
    assert body["independent_of_toolbox"] is True
    assert "hemoglobin" in body["no_claims"]
    assert "diagnosis" in body["no_claims"]
    assert "screening" in body["no_claims"]

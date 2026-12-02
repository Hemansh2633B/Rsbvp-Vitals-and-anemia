"""InferenceService tests (Phase 3): unified interface, error handling, no fabrication."""
import numpy as np
import pytest

from research.backends.base import RecordingInput
from engine.integration.inference_service import InferenceService, InferenceRequest
from engine.integration.config_manager import default_inference_config


def _make_recording(n=600, fs=30.0, seed=1):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fs
    pulse = np.sin(2 * np.pi * 1.0 * t) * 0.1 + 1.0
    rgb = np.stack([pulse, pulse * 0.9, pulse * 0.8], axis=1)
    return RecordingInput(
        recording_id="inf-rec", timestamps_s=t,
        rois={"forehead": rgb}, sampling_rate_hz=fs)


def test_infer_returns_records_and_metadata():
    svc = InferenceService()
    req = InferenceRequest(recording=_make_recording(), algorithm="POS",
                           session_id="sess", use_toolbox_subprocess=False)
    resp = svc.infer(req)
    assert resp.windows_total > 0
    assert len(resp.records) == resp.windows_total
    for r in resp.records:
        assert r.session_id == "sess"
        assert r.config_id is not None
        assert len(r.config_id) == 16
        assert r.engine == "rsbvp_reference"
        assert r.engine_version == "1.0.0"
        assert r.measurement_available == (r.estimated_hr_bpm is not None)
        if r.estimated_hr_bpm is None:
            assert r.pulse_signal is None or r.signal_quality.startswith(("rejected", "unavailable", "low_quality"))
    assert resp.backend is not None
    assert resp.backend.name == "rsbvp_reference"


def test_infer_unsupported_algorithm_errors_no_records():
    svc = InferenceService()
    req = InferenceRequest(recording=_make_recording(), algorithm="LGI",
                           use_toolbox_subprocess=False)
    resp = svc.infer(req)
    assert resp.windows_total == 0
    assert len(resp.errors) > 0
    assert "video-domain" in resp.errors[0]


def test_infer_missing_backend_is_reported_not_fabricated():
    svc = InferenceService()
    req = InferenceRequest(recording=_make_recording(), algorithm="POS",
                           use_toolbox_subprocess=True, toolbox_backend=None)
    resp = svc.infer(req)
    assert resp.windows_total == 0
    assert any("no toolbox_backend" in e for e in resp.errors)


def test_available_engines_shape():
    svc = InferenceService()
    engines = svc.available_engines()
    assert "rsbvp_reference" in engines
    assert "rsbvp_toolbox_adapter" in engines
    assert engines["rsbvp_reference"]["available"] is True
    assert engines["rsbvp_toolbox_adapter"]["engine_version"] == \
        "b7500b848f84ad7f86e277b4612563b69f4f88f9"


def test_default_config_is_content_addressed():
    c1 = default_inference_config(algorithm="POS", engine="rsbvp_reference")
    c2 = default_inference_config(algorithm="POS", engine="rsbvp_reference")
    assert c1.config_id == c2.config_id
    assert len(c1.configuration_hash) == 64

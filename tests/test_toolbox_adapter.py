"""ToolboxAdapter tests (Phase 1): in-process classical, unsupported algorithms,
subprocess delegation, neural gating. No fabrication: failures yield None."""
import numpy as np
import pytest

from research.backends.base import RecordingInput, UnsupportedAlgorithm
from research.backends.schema import BenchmarkRecord
from engine.integration.toolbox_adapter import (
    ToolboxAdapter, INPROCESS_CLASSICAL, VIDEO_DOMAIN_CLASSICAL,
    NEURAL_MODELS, PINNED_COMMIT,
)


def _make_recording(n=600, fs=30.0, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fs
    # synthetic quasi-periodic "RGB" with a pulse at ~60 bpm (1 Hz)
    pulse = np.sin(2 * np.pi * 1.0 * t) * 0.1 + 1.0
    rgb = np.stack([pulse, pulse * 0.9 + 0.05 * rng.standard_normal(n),
                    pulse * 0.8 + 0.05 * rng.standard_normal(n)], axis=1)
    return RecordingInput(
        recording_id="syn-rec",
        timestamps_s=t,
        rois={"forehead": rgb, "left_cheek": rgb * 0.95},
        sampling_rate_hz=fs,
        participant_id="p1",
    )


def test_adapter_info_and_available():
    adapter = ToolboxAdapter()
    assert adapter.available()[0] is True
    info = adapter.info()
    assert info.name == "rsbvp_toolbox_adapter"
    assert info.pinned_commit == PINNED_COMMIT


def test_supported_algorithms():
    adapter = ToolboxAdapter()
    sup = adapter.supported_algorithms()
    for a in INPROCESS_CLASSICAL:
        assert a in sup
    for a in VIDEO_DOMAIN_CLASSICAL:
        assert a in sup
    for m in NEURAL_MODELS:
        assert m in sup


def test_run_inprocess_classical_returns_records():
    adapter = ToolboxAdapter()
    rec = _make_recording(n=180, fs=30.0)
    rec = _make_recording(n=600, fs=30.0)
    result = adapter.run_inprocess(
        rec, algorithms=["POS", "GREEN", "CHROM", "ICA", "PBV"],
        window_seconds=12.0, step_seconds=6.0)
    assert len(result.records) > 0
    for r in result.records:
        assert isinstance(r, BenchmarkRecord)
        assert r.algorithm in INPROCESS_CLASSICAL
        assert r.engine == "rsbvp_reference"
        assert r.engine_version == "1.0.0"
        # missing is None, never zero
        if r.estimated_hr_bpm is None:
            assert r.measurement_available is False
        else:
            assert r.measurement_available is True
            assert 42 < r.estimated_hr_bpm < 210


def test_run_inprocess_session_config_ids():
    adapter = ToolboxAdapter()
    rec = _make_recording(n=180, fs=30.0)
    result = adapter.run_inprocess(
        rec, algorithms=["POS"], window_seconds=12.0, step_seconds=6.0,
        session_id="sess-42", config_id="cfg-99")
    assert all(r.session_id == "sess-42" for r in result.records)
    assert all(r.config_id == "cfg-99" for r in result.records)


def test_inprocess_rejects_video_domain_algorithms():
    adapter = ToolboxAdapter()
    rec = _make_recording(n=180, fs=30.0)
    for alg in VIDEO_DOMAIN_CLASSICAL:
        with pytest.raises(UnsupportedAlgorithm):
            adapter.run_inprocess(rec, algorithms=[alg], window_seconds=12.0, step_seconds=6.0)


def test_inprocess_rejects_unknown_algorithm():
    adapter = ToolboxAdapter()
    rec = _make_recording(n=180, fs=30.0)
    with pytest.raises(UnsupportedAlgorithm):
        adapter.run_inprocess(rec, algorithms=["NOT_A_METHOD"], window_seconds=12.0, step_seconds=6.0)


def test_subprocess_without_backend_raises():
    adapter = ToolboxAdapter()
    rec = _make_recording(n=180, fs=30.0)
    with pytest.raises(TypeError):
        adapter.run_subprocess(None, rec)


def test_pinned_commit_recorded():
    assert PINNED_COMMIT == "b7500b848f84ad7f86e277b4612563b69f4f88f9"

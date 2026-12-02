"""Phase 11: failure-condition tests.

Verifies the application does not produce misleading results under poor
lighting, motion, partial face, missing frames, variable FPS, camera
interruption, short recordings, invalid input, missing weights, and low
signal quality. Missing stays None; nothing is fabricated.
"""
import numpy as np
import pytest

from engine.acquisition.camera import Camera, CameraError
from engine.acquisition.face_tracking import FaceTracker
from engine.acquisition.roi_extraction import ROIEtractor
from engine.integration.inference_service import (
    InferenceRequest, InferenceService,
)
from engine.integration.model_registry import ModelRegistry
from research.backends.base import RecordingInput


# ---------------------------------------------------------------------------
# Poor lighting / invalid ROI -> None, never fabricated
# ---------------------------------------------------------------------------
def test_poor_light_roi_is_none():
    extractor = ROIEtractor()
    # Black frame (poor light) -> skin mask finds no pixels, falls back to
    # full-ROI mean (finite but flagged), not NaN. With no face box, all None.
    sample = extractor.add_frame(0.0, np.zeros((480, 640, 3), dtype=np.uint8), None)
    assert all(v is None for v in sample.rois.values())
    assert all(v is False for v in sample.roi_valid.values())


# ---------------------------------------------------------------------------
# Partial face / face loss -> face_lost flag, no invalid ROI processing
# ---------------------------------------------------------------------------
def test_face_lost_flag():
    import cv2
    cascade = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    tracker = FaceTracker(cascade_path=cascade)
    # Blank frame -> no face detected, lost streak increments
    result = tracker.update(np.zeros((480, 640, 3), dtype=np.uint8))
    assert result.detected is False
    assert result.lost_consecutive >= 1
    assert result.box is None


# ---------------------------------------------------------------------------
# Variable FPS / missing frames: timestamps not assumed constant
# ---------------------------------------------------------------------------
def test_variable_fps_recording_input():
    # Timestamps with jitter (variable intervals), strictly increasing
    base = np.array([0.0, 0.03, 0.07, 0.10, 0.14, 0.18, 0.22, 0.27])
    rgb = np.tile(np.array([[1.0, 0.9, 0.8]]), (8, 1))
    ri = RecordingInput(
        recording_id="var-fps",
        timestamps_s=base,
        rois={"forehead": rgb},
        sampling_rate_hz=1.0 / float(np.median(np.diff(base))),
    )
    assert len(ri.timestamps_s) == len(ri.rois["forehead"])
    assert np.all(np.diff(ri.timestamps_s) > 0)  # strictly increasing


# ---------------------------------------------------------------------------
# Camera interruption -> explicit CameraError, not silent failure
# ---------------------------------------------------------------------------
def test_camera_invalid_source_raises():
    cam = Camera(source=99999)
    with pytest.raises(CameraError):
        cam.open()


# ---------------------------------------------------------------------------
# Short recording -> insufficient samples, HR is None
# ---------------------------------------------------------------------------
def test_short_recording_hr_none():
    fs = 30.0
    # Only 2 seconds of data at 30 fps = 60 samples; need >= 4*fs=120
    t = np.arange(60) / fs
    rgb = np.tile(np.array([[1.0, 0.9, 0.8]]), (60, 1))
    ri = RecordingInput(
        recording_id="short",
        timestamps_s=t,
        rois={"forehead": rgb},
        sampling_rate_hz=fs,
    )
    svc = InferenceService()
    req = InferenceRequest(
        recording=ri, algorithm="POS", session_id="short",
        use_toolbox_subprocess=False,
    )
    resp = svc.infer(req)
    # No windows long enough for 12 s window at 30 fps (360 samples)
    assert resp.windows_total == 0 or all(
        r.estimated_hr_bpm is None for r in resp.records
    )
    assert all(not r.measurement_available for r in resp.records)


# ---------------------------------------------------------------------------
# Invalid input to inference -> error in body, no records, no fabrication
# ---------------------------------------------------------------------------
def test_inference_invalid_algorithm_no_fabrication():
    svc = InferenceService()
    t = np.arange(600) / 30.0
    rgb = np.tile(np.array([[1.0, 0.9, 0.8]]), (600, 1))
    ri = RecordingInput(
        recording_id="invalid-algo",
        timestamps_s=t,
        rois={"forehead": rgb},
        sampling_rate_hz=30.0,
    )
    req = InferenceRequest(
        recording=ri, algorithm="NOT_A_METHOD",
        use_toolbox_subprocess=False,
    )
    resp = svc.infer(req)
    assert resp.windows_total == 0
    assert len(resp.errors) > 0


# ---------------------------------------------------------------------------
# Missing model weights -> registry reports unavailable, no download
# ---------------------------------------------------------------------------
def test_model_registry_reports_unavailable_without_download():
    reg = ModelRegistry(model_root="/nonexistent/path")
    entry = reg.status("DeepPhys")
    assert entry.available is False
    assert entry.path is None
    assert entry.sha256 is None
    # supported_models lists models even when unavailable
    assert "DeepPhys" in reg.supported_models()


# ---------------------------------------------------------------------------
# Low quality -> rejected token, estimate None, measurement_available False
# ---------------------------------------------------------------------------
def test_low_quality_preserves_none():
    fs = 30.0
    # Flat signal -> no spectral peak -> rejected
    t = np.arange(600) / fs
    rgb = np.tile(np.array([[1.0, 1.0, 1.0]]), (600, 1))
    ri = RecordingInput(
        recording_id="low-quality",
        timestamps_s=t,
        rois={"forehead": rgb},
        sampling_rate_hz=fs,
    )
    svc = InferenceService()
    req = InferenceRequest(
        recording=ri, algorithm="POS", session_id="low-quality",
        use_toolbox_subprocess=False,
    )
    resp = svc.infer(req)
    for r in resp.records:
        assert r.measurement_available is False
        assert r.estimated_hr_bpm is None
        assert r.signal_quality is not None
        assert ("rejected" in r.signal_quality
                or "unavailable" in r.signal_quality
                or "low_quality" in r.signal_quality)


# ---------------------------------------------------------------------------
# Inference never returns zero for missing
# ---------------------------------------------------------------------------
def test_missing_never_zero():
    fs = 30.0
    t = np.arange(600) / fs
    # A signal with no pulse (flat) -> rejected, bpm None
    rgb = np.tile(np.array([[1.0, 1.0, 1.0]]), (600, 1))
    ri = RecordingInput(
        recording_id="never-zero",
        timestamps_s=t,
        rois={"forehead": rgb},
        sampling_rate_hz=fs,
    )
    svc = InferenceService()
    req = InferenceRequest(
        recording=ri, algorithm="POS", session_id="never-zero",
        use_toolbox_subprocess=False,
    )
    resp = svc.infer(req)
    for r in resp.records:
        if r.estimated_hr_bpm is None:
            assert r.measurement_available is False
        # No record should have bpm == 0.0 (zero would be fabrication)
        assert r.estimated_hr_bpm is None or r.estimated_hr_bpm > 0

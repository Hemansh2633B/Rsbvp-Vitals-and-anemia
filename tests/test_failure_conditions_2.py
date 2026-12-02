"""Phase 11: additional failure-condition tests.

Camera interruption mid-session, invalid ROI mid-stream, variable FPS with
large gaps, invalid input to QA assessor. Missing stays None; nothing
fabricated.
"""
import numpy as np
import pytest

from analysis.signal_quality import SignalQualityAssessor
from engine.acquisition.camera import Camera, CameraError
from engine.acquisition.roi_extraction import ROIEtractor


# ---------------------------------------------------------------------------
# Camera interruption mid-session
# ---------------------------------------------------------------------------
def _camera_available() -> bool:
    cam = Camera(source=0)
    try:
        cam.open()
        cam.stop()
        return True
    except CameraError:
        return False


def test_camera_stop_then_restart():
    """Camera can be stopped and restarted without leaking state."""
    if not _camera_available():
        pytest.skip("no camera available in this environment")
    cam = Camera(source=0)
    cam.start()
    assert cam.is_opened()
    cam.stop()
    assert not cam.is_opened()
    # Restart works
    cam.start()
    assert cam.is_opened()
    cam.stop()


def test_camera_status_after_stop():
    if not _camera_available():
        pytest.skip("no camera available in this environment")
    cam = Camera(source=0)
    cam.start()
    cam.stop()
    st = cam.status()
    assert st.opened is False
    assert st.buffer_size == 0


# ---------------------------------------------------------------------------
# Invalid ROI mid-stream -> None, never fabricated
# ---------------------------------------------------------------------------
def test_roi_invalid_mid_stream():
    extractor = ROIEtractor()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    # First frame with a face
    s1 = extractor.add_frame(0.0, frame, (200, 150, 240, 300))
    assert all(v is not None for v in s1.rois.values())
    # Second frame with no face -> all ROIs None
    s2 = extractor.add_frame(1.0 / 30.0, frame, None)
    assert all(v is None for v in s2.rois.values())
    assert all(v is False for v in s2.roi_valid.values())
    # Result tracks both valid and invalid counts
    res = extractor.result()
    assert res.total_frames == 2
    assert res.roi_valid_counts["forehead"] == 1
    assert res.roi_invalid_counts["forehead"] == 1


# ---------------------------------------------------------------------------
# Variable FPS with large gap -> irregular timestamps rejection
# ---------------------------------------------------------------------------
def test_variable_fps_large_gap_rejected():
    assessor = SignalQualityAssessor()
    # Timestamps with a large gap (0.5 s when median is ~0.033 s)
    timestamps = [0.0, 0.033, 0.066, 0.5, 0.533, 0.566]
    v = assessor.assess_window(
        face_detected=True,
        frame_count=6,
        timestamps=timestamps,
        roi_valid={"forehead": True, "left_cheek": True, "right_cheek": True},
        motion_score=0.2,
        spectral={"peak_fraction": 0.35, "snr_db": 8.0, "separation_ratio": 5.0},
        estimator_agreements={},
        candidate_bpm=70.0,
        trustworthy_estimators=[69.0, 70.0, 71.0],
        acquisition_ok=True,
        roi_coverage={"forehead": 0.8, "left_cheek": 0.7, "right_cheek": 0.7},
        duration_seconds=0.566,
    )
    assert v.status != "valid"
    assert v.concepts["temporal_acquisition"].status == "fail"


# ---------------------------------------------------------------------------
# Invalid input to QA assessor -> safe rejection, no crash
# ---------------------------------------------------------------------------
def test_qa_empty_timestamps():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(
        face_detected=True,
        frame_count=0,
        timestamps=[],
        roi_valid={"forehead": True},
        motion_score=0.2,
        spectral={"peak_fraction": 0.35, "snr_db": 8.0, "separation_ratio": 5.0},
        estimator_agreements={},
        candidate_bpm=70.0,
        trustworthy_estimators=[70.0],
        acquisition_ok=True,
        roi_coverage={"forehead": 0.8},
        duration_seconds=0.0,
    )
    assert v.status != "valid"
    assert v.concepts["temporal_acquisition"].status == "fail"


# ---------------------------------------------------------------------------
# Camera invalid source -> CameraError
# ---------------------------------------------------------------------------
def test_camera_invalid_source_raises_camera_error():
    cam = Camera(source=99999)
    with pytest.raises(CameraError):
        cam.open()


# ---------------------------------------------------------------------------
# Signal quality: missing estimator list -> not enough trustworthy estimators
# ---------------------------------------------------------------------------
def test_qa_no_trustworthy_estimators():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(
        face_detected=True,
        frame_count=360,
        timestamps=list(i / 30.0 for i in range(360)),
        roi_valid={"forehead": True, "left_cheek": True, "right_cheek": True},
        motion_score=0.2,
        spectral={"peak_fraction": 0.35, "snr_db": 8.0, "separation_ratio": 5.0},
        estimator_agreements={},
        candidate_bpm=70.0,
        trustworthy_estimators=[],  # none pass reliability
        acquisition_ok=True,
        roi_coverage={"forehead": 0.8, "left_cheek": 0.7, "right_cheek": 0.7},
        duration_seconds=12.0,
    )
    assert v.status != "valid"
    assert v.concepts["algorithm_agreement"].status == "fail"

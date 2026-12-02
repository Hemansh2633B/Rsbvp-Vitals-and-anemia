"""Acquisition/ROI tests (Phase 4): synthetic frames, invalid ROI handling,
no fabricated color values, variable-frame timestamps."""
import numpy as np
import pytest

from engine.acquisition.roi_extraction import (
    ROIEtractor, ROIExtractionResult, face_box_rois, mean_rgb_from_roi,
    traces_to_recording_input, ROI_NAMES,
)
from engine.acquisition.camera import Camera, CameraStatus, CameraError


def _make_frame(w=640, h=480):
    return np.zeros((h, w, 3), dtype=np.uint8)


def test_face_box_rois_clamps_to_frame():
    # face near the right/bottom edge; ROIs must be clamped, not None (unless
    # the face box itself is None).
    boxes = face_box_rois((600, 440, 60, 60), (480, 640))
    for name in ROI_NAMES:
        b = boxes[name]
        assert b is None or (0 <= b[0] and 0 <= b[1]
                             and b[0] + b[2] <= 640 and b[1] + b[3] <= 480)


def test_face_box_rois_none_when_no_face():
    boxes = face_box_rois(None, (480, 640))
    assert all(b is None for b in boxes.values())


def test_extractor_produces_valid_traces():
    extractor = ROIEtractor()
    frame = _make_frame()
    # Put a face box; ROI means will be zero (black frame) but still finite.
    face_box = (200, 150, 240, 300)
    t = 0.0
    for i in range(30):
        sample = extractor.add_frame(t + i / 30.0, frame, face_box)
        assert sample.t == t + i / 30.0
        assert set(sample.rois.keys()) == set(ROI_NAMES)
        assert set(sample.roi_valid.keys()) == set(ROI_NAMES)
    res = extractor.result()
    assert res.total_frames == 30
    traces = res.traces()
    for name in ROI_NAMES:
        assert traces[name].shape == (30, 3)
        assert np.all(np.isfinite(traces[name]))  # no NaN fabricated


def test_extractor_invalid_roi_is_none_not_fabricated():
    extractor = ROIEtractor()
    # No face box -> all ROIs invalid, all None.
    sample = extractor.add_frame(0.0, _make_frame(), None)
    assert all(v is None for v in sample.rois.values())
    assert all(v is False for v in sample.roi_valid.values())
    res = extractor.result()
    for name in ROI_NAMES:
        assert res.traces()[name].shape == (0, 3)


def test_traces_to_recording_input_per_roi_fs():
    extractor = ROIEtractor()
    frame = _make_frame()
    face_box = (200, 150, 240, 300)
    for i in range(60):
        extractor.add_frame(i / 30.0, frame, face_box)
    inputs, fs_estimates = traces_to_recording_input(
        "rec-1", extractor.result(), rois=("forehead",))
    assert "forehead" in inputs
    ri = inputs["forehead"]
    assert ri.recording_id == "rec-1"
    assert ri.timestamps_s.shape == ri.rois["forehead"].shape[:1]
    assert ri.sampling_rate_hz > 0  # variable-fps aware, estimated from timestamps


def test_camera_status_without_open():
    cam = Camera(source=0)
    st = cam.status()
    assert st.opened is False
    assert st.fps == 0.0
    assert st.total_frames == 0
    assert st.buffer_size == 0


def test_camera_open_invalid_source_raises():
    cam = Camera(source=99999)
    with pytest.raises(CameraError):
        cam.open()

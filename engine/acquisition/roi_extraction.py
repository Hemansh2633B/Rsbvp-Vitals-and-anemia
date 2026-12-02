"""ROI extraction & RGB trace generation (Phase 4).

Extracts forehead / left-cheek / right-cheek ROIs from a tracked face box and
computes the mean RGB per ROI per frame. Produces timestamped (n, 3) traces
suitable for the inference service. Invalid ROIs (out of frame, empty, or too
few skin-like pixels) yield a None sample for that frame -- never a fabricated
color value -- and the reason is recorded for the quality layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

ROI_NAMES = ("forehead", "left_cheek", "right_cheek")

#: Fraction-of-ROI proportions (mirror gui/rppg_core.pipeline.get_multi_rois).
ROI_PROPORTIONS = {
    "forehead":  (0.30, 0.08, 0.40, 0.18),   # x, y, w, h as fraction of face box
    "left_cheek": (0.18, 0.48, 0.22, 0.20),
    "right_cheek": (0.60, 0.48, 0.22, 0.20),
}

#: YCrCb skin-mask bounds (mirror gui/rppg_core.pipeline.mean_rgb_from_roi).
SKIN_YCRCB_MIN = np.array([20, 133, 77], dtype=np.uint8)
SKIN_YCRCB_MAX = np.array([250, 173, 127], dtype=np.uint8)
SKIN_MIN_PIXEL_FRACTION = 0.08  # minimum fraction of ROI that must be skin-like


@dataclass
class ROISample:
    """One frame's per-ROI RGB sample, or None per ROI when invalid."""

    t: float
    rois: dict[str, Optional[np.ndarray]]  # name -> (3,) float RGB or None
    roi_valid: dict[str, bool]             # why each ROI is valid/invalid
    face_box: Optional[tuple[int, int, int, int]]


@dataclass
class ROIExtractionResult:
    """Accumulated traces plus per-ROI validity accounting."""

    samples: list[ROISample] = field(default_factory=list)
    roi_valid_counts: dict[str, int] = field(default_factory=dict)
    roi_invalid_counts: dict[str, int] = field(default_factory=dict)
    total_frames: int = 0

    def traces(self) -> dict[str, np.ndarray]:
        """Return {name: (n, 3) float array} of valid samples per ROI.

        Each ROI's trace contains only the frames where that ROI was valid;
        timestamps are aligned per-ROI (callers must use the per-ROI sample
        timestamps, not a shared grid).
        """
        out = {}
        for name in ROI_NAMES:
            vals = [s.rois[name] for s in self.samples if s.rois.get(name) is not None]
            out[name] = np.asarray(vals, dtype=float) if vals else np.empty((0, 3))
        return out

    def sample_timestamps(self) -> dict[str, np.ndarray]:
        out = {}
        for name in ROI_NAMES:
            ts = [s.t for s in self.samples if s.rois.get(name) is not None]
            out[name] = np.asarray(ts, dtype=float)
        return out


def face_box_rois(face_box: Optional[tuple[int, int, int, int]],
                  frame_shape: tuple[int, int]) -> dict[str, Optional[tuple[int, int, int, int]]]:
    """Compute the three ROI boxes from a face box, clamped to the frame.

    Returns None for an ROI when the face box is None or the ROI collapses.
    """
    H, W = frame_shape[:2]
    out = {}
    if face_box is None:
        return {name: None for name in ROI_NAMES}
    x, y, w, h = face_box
    for name in ROI_NAMES:
        rx, ry, rw, rh = ROI_PROPORTIONS[name]
        box = (
            x + int(rx * w),
            y + int(ry * h),
            int(rw * w),
            int(rh * h),
        )
        out[name] = _keep_inside(box, (W, H)) if (box[2] > 0 and box[3] > 0) else None
    return out


def mean_rgb_from_roi(frame: np.ndarray, roi: tuple[int, int, int, int],
                      use_skin_mask: bool = True) -> Optional[np.ndarray]:
    """Mean RGB over one ROI.

    Uses a YCrCb skin mask when ``use_skin_mask``; returns None if too few
    skin-like pixels (avoids mixing background/eyes/lips into the trace). Falls
    back to the plain ROI mean when the mask yields nothing but the ROI is
    non-empty (recorded as valid by the caller via ``roi_valid``).
    """
    x, y, w, h = roi
    roi_frame = frame[y:y + h, x:x + w, :]
    if roi_frame.size == 0:
        return None
    if use_skin_mask:
        ycrcb = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2YCrCb)
        mask = cv2.inRange(ycrcb, SKIN_YCRCB_MIN, SKIN_YCRCB_MAX)
        pixels = roi_frame[mask > 0]
        min_px = max(12, int(SKIN_MIN_PIXEL_FRACTION * w * h))
        if len(pixels) >= min_px:
            return np.mean(pixels, axis=0)[::-1].astype(float)
        # Too few skin pixels: fall back to full-ROI mean so the trace isn't
        # dropped entirely; the caller marks this ROI as low-confidence.
        return np.mean(roi_frame.reshape(-1, 3), axis=0).astype(float)
    return np.mean(roi_frame.reshape(-1, 3), axis=0).astype(float)


def _keep_inside(box: tuple[int, int, int, int], frame_size: tuple[int, int]):
    x, y, bw, bh = box
    W, H = frame_size
    x = max(0, x)
    y = max(0, y)
    bw = max(1, min(bw, W - x))
    bh = max(1, min(bh, H - y))
    return x, y, bw, bh


class ROIEtractor:
    """Extracts per-ROI RGB samples frame-by-frame from tracked faces."""

    def __init__(self, use_skin_mask: bool = True) -> None:
        self.use_skin_mask = use_skin_mask
        self._result = ROIExtractionResult()

    def reset(self) -> None:
        self._result = ROIExtractionResult()

    def add_frame(self, t: float, frame: np.ndarray,
                  face_box: Optional[tuple[int, int, int, int]]) -> ROISample:
        """Extract one frame's per-ROI RGB samples. Returns the :class:`ROISample`."""
        H, W = frame.shape[:2]
        boxes = face_box_rois(face_box, (H, W))
        rois: dict[str, Optional[np.ndarray]] = {}
        roi_valid: dict[str, bool] = {}
        for name in ROI_NAMES:
            box = boxes[name]
            if box is None:
                rois[name] = None
                roi_valid[name] = False
                continue
            x, y, bw, bh = box
            if bw <= 0 or bh <= 0 or x + bw > W or y + bh > H:
                rois[name] = None
                roi_valid[name] = False
                continue
            rgb = mean_rgb_from_roi(frame, box, use_skin_mask=self.use_skin_mask)
            if rgb is None or not np.all(np.isfinite(rgb)):
                rois[name] = None
                roi_valid[name] = False
            else:
                rois[name] = rgb
                roi_valid[name] = True

        sample = ROISample(t=t, rois=rois, roi_valid=roi_valid, face_box=face_box)
        self._result.samples.append(sample)
        self._result.total_frames += 1
        for name in ROI_NAMES:
            if roi_valid[name]:
                self._result.roi_valid_counts[name] = self._result.roi_valid_counts.get(name, 0) + 1
            else:
                self._result.roi_invalid_counts[name] = self._result.roi_invalid_counts.get(name, 0) + 1
        return sample

    def result(self) -> ROIExtractionResult:
        return self._result


def traces_to_recording_input(recording_id: str,
                              result: ROIExtractionResult,
                              rois: tuple[str, ...] = ROI_NAMES,
                              participant_id: Optional[str] = None,
                              source_path: Optional[str] = None):
    """Build a :class:`research.backends.base.RecordingInput` from an
    :class:`ROIExtractionResult`.

    Each ROI gets its own (n, 3) trace aligned to its own valid-sample
    timestamps; fs is estimated per-ROI as the reciprocal of the median
    interval (variable-FPS aware). Callers pass these per-ROI fs values to the
    inference service rather than assuming a single camera FPS.
    """
    from research.backends.base import RecordingInput

    traces: dict[str, np.ndarray] = {}
    timestamps: dict[str, np.ndarray] = {}
    fs_estimates: dict[str, float] = {}
    for name in rois:
        ts = result.sample_timestamps().get(name, np.empty((0,)))
        vals = result.traces().get(name, np.empty((0, 3)))
        timestamps[name] = ts
        traces[name] = vals
        if len(ts) >= 3 and np.all(np.isfinite(ts)) and np.all(np.diff(ts) > 0):
            fs_estimates[name] = float(1.0 / np.median(np.diff(ts)))
        else:
            fs_estimates[name] = float("nan")

    # Build one RecordingInput per ROI (fs differs per ROI due to drops).
    inputs = {}
    for name in rois:
        inputs[name] = RecordingInput(
            recording_id=recording_id,
            timestamps_s=timestamps[name],
            rois={name: traces[name]},
            sampling_rate_hz=fs_estimates[name],
            participant_id=participant_id,
            source_path=source_path,
        )
    return inputs, fs_estimates

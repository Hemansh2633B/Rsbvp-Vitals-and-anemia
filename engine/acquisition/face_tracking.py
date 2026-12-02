"""Face detection & tracking (Phase 4).

Wraps OpenCV's Haar-cascade face detector with simple temporal smoothing.
Temporary face loss is reported explicitly (``face_not_detected`` /
``roi_lost``) so the quality layer can gate measurements; the rolling buffer
is preserved and no invalid ROI is ever processed.

The Haar cascade XML is resolved from an absolute path (never a CWD-relative
path -- see the portability hazard in the rPPG-Toolbox ``BaseLoader``).
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

#: Detect every frame (simple, robust). Set False to only re-detect when lost.
DETECT_EVERY_FRAME = True
#: How many consecutive lost frames before declaring the face lost.
LOST_CONSECUTIVE_FRAMES = 12
#: Min face size (pixels) at 640x480; scales with frame size.
MIN_FACE_FRACTION = 0.10


@dataclass
class FaceTrackResult:
    """Outcome of tracking one frame."""

    box: Optional[tuple[int, int, int, int]]  # (x, y, w, y) or None when lost
    detected: bool
    tracking: bool            # True if box came from the tracker (not fresh detect)
    lost_consecutive: int
    face_lost: bool           # True if lost for >= LOST_CONSECUTIVE_FRAMES
    center_shift: Optional[float]  # normalized center shift vs previous box
    size_change: Optional[float]   # relative size change vs previous box


class FaceTracker:
    """Haar-cascade detection with optional KCF tracking between detections."""

    def __init__(self, cascade_path: str,
                 min_face_fraction: float = MIN_FACE_FRACTION,
                 detect_every_frame: bool = DETECT_EVERY_FRAME,
                 lost_consecutive_frames: int = LOST_CONSECUTIVE_FRAMES) -> None:
        if not os.path.isabs(cascade_path):
            raise ValueError(
                "cascade_path must be absolute (CWD-relative cascade XML is a "
                "portability hazard).")
        self.cascade_path = cascade_path
        self.cascade = cv2.CascadeClassifier(cascade_path)
        if self.cascade.empty():
            raise ValueError(f"cannot load Haar cascade from {cascade_path}")
        self.min_face_fraction = min_face_fraction
        self.detect_every_frame = detect_every_frame
        self.lost_consecutive_frames = lost_consecutive_frames

        self._tracker: Optional[cv2.Tracker] = None
        self._track_box: Optional[tuple[int, int, int, int]] = None
        self._prev_box: Optional[tuple[int, int, int, int]] = None
        self._lost_streak = 0
        self._frame_size: Optional[tuple[int, int]] = None

    # ---------------------------------------------------------------- public
    def update(self, frame: np.ndarray) -> FaceTrackResult:
        """Track the face in ``frame``. Returns a :class:`FaceTrackResult`."""
        h, w = frame.shape[:2]
        self._frame_size = (w, h)
        min_side = max(20, int(self.min_face_fraction * min(w, h)))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        box = self._detect_or_track(gray)

        if box is not None:
            x, y, bw, bh = box
            box = _keep_inside(box, (w, h))
            self._track_box = box
            self._lost_streak = 0
            tracking = self._tracker is not None
            center_shift, size_change = self._motion(box)
            self._prev_box = box
            return FaceTrackResult(
                box=box, detected=True, tracking=tracking,
                lost_consecutive=0, face_lost=False,
                center_shift=center_shift, size_change=size_change)
        else:
            # Face not detected in this frame.
            self._lost_streak += 1
            face_lost = self._lost_streak >= self.lost_consecutive_frames
            if not self.detect_every_frame:
                # Keep attempting the tracker; on sustained loss, reset tracker.
                if face_lost and self._tracker is not None:
                    self._tracker = None
                    self._track_box = None
            return FaceTrackResult(
                box=None, detected=False, tracking=False,
                lost_consecutive=self._lost_streak, face_lost=face_lost,
                center_shift=None, size_change=None)

    # ---------------------------------------------------------------- internals
    def _detect_or_track(self, gray: np.ndarray) -> Optional[tuple[int, int, int, int]]:
        if self.detect_every_frame or self._tracker is None:
            return self._detect(gray)
        # Try the tracker first; if it fails, fall back to detection next frame.
        ok, box = self._tracker.update(gray)
        if ok:
            x, y, bw, bh = [int(v) for v in box]
            if bw > 0 and bh > 0:
                return (x, y, bw, bh)
        # Tracker failed: drop it so detection runs next frame.
        self._tracker = None
        self._track_box = None
        return None

    def _detect(self, gray: np.ndarray) -> Optional[tuple[int, int, int, int]]:
        h, w = gray.shape[:2]
        min_side = max(20, int(self.min_face_fraction * min(w, h)))
        faces = self.cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=4, minSize=(min_side, min_side))
        if len(faces) == 0:
            return None
        faces = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
        x, y, bw, bh = [int(v) for v in faces[0]]
        # Initialise the tracker so subsequent frames can track without
        # re-running the (expensive) detector every frame.
        try:
            self._tracker = cv2.TrackerKCF_create()
            self._tracker.init(gray, (x, y, bw, bh))
        except Exception:
            self._tracker = None
        return (x, y, bw, bh)

    def _motion(self, box: tuple[int, int, int, int]) -> tuple[Optional[float], Optional[float]]:
        if self._prev_box is None:
            return None, None
        x0, y0, w0, h0 = self._prev_box
        x1, y1, w1, h1 = box
        c0 = (x0 + w0 / 2.0, y0 + h0 / 2.0)
        c1 = (x1 + w1 / 2.0, y1 + h1 / 2.0)
        scale = max(1.0, min(w0, h0))
        center_shift = float(((c1[0] - c0[0]) ** 2 + (c1[1] - c0[1]) ** 2) ** 0.5 / scale)
        size_change = float(abs((w1 * h1) - (w0 * h0)) / (w0 * h0 + 1e-9))
        return center_shift, size_change


def _keep_inside(box: tuple[int, int, int, int], frame_size: tuple[int, int]):
    x, y, bw, bh = box
    W, H = frame_size
    x = max(0, x)
    y = max(0, y)
    bw = max(1, min(bw, W - x))
    bh = max(1, min(bh, H - y))
    return x, y, bw, bh

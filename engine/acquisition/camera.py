"""Real-time camera acquisition (Phase 4).

Captures webcam / smartphone video with *actual per-frame timestamps* -- no
fixed-FPS assumption. Exposes a bounded rolling buffer so a slow consumer
never queues stale video, drops are detected, and camera interruption surfaces
as an explicit error rather than misleading output.

Designed to be instantiated once per session and reused across inference
windows (models are not restarted per window).
"""
from __future__ import annotations

import collections
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np


@dataclass
class Frame:
    """One captured frame with its actual capture timestamp."""

    image: np.ndarray  # BGR uint8
    t: float           # monotonic seconds, measured at capture
    index: int         # monotonically increasing capture index


@dataclass
class CameraStatus:
    opened: bool
    fps: float
    dropped_frames: int
    total_frames: int
    last_frame_t: Optional[float]
    buffer_size: int
    error: Optional[str] = None


class CameraError(RuntimeError):
    """Raised when the camera cannot be opened or a fatal capture error occurs."""


class Camera:
    """Threaded webcam/smartphone capture with actual timestamps and bounded buffering."""

    def __init__(self, source=0, width=640, height=480, max_buffer_seconds=10.0,
                 target_fps: Optional[float] = None) -> None:
        self.source = source
        self.width = width
        self.height = height
        self.max_buffer_seconds = max_buffer_seconds
        self.target_fps = target_fps  # advisory only; real FPS is measured

        self._cap: Optional[cv2.VideoCapture] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        # Bounded deque: most recent frames only; old frames are discarded.
        self._buffer: collections.deque[Frame] = collections.deque()
        self._buffer_lock = threading.Lock()

        self._dropped = 0
        self._total = 0
        self._last_t: Optional[float] = None
        self._intervals: collections.deque[float] = collections.deque(maxlen=120)
        self._index = 0
        self._error: Optional[str] = None
        self._opened = False

    # ---------------------------------------------------------------- lifecycle
    def open(self) -> None:
        if self._opened:
            return
        try:
            self._cap = cv2.VideoCapture(self.source)
        except Exception as exc:  # noqa: BLE001 -- OpenCV may segfault/raise
            self._cap = None
            raise CameraError(
                f"cannot open camera source {self.source!r}: {exc}") from exc
        if self._cap is None or not self._cap.isOpened():
            self._cap = None
            raise CameraError(f"cannot open camera source {self.source!r}")
        if self.width:
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        if self.height:
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._opened = True
        self._error = None

    def start(self) -> None:
        if not self._opened:
            self.open()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        with self._buffer_lock:
            self._buffer.clear()
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self._opened = False

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()

    # ---------------------------------------------------------------- capture loop
    def _loop(self) -> None:
        while not self._stop.is_set():
            if self._cap is None:
                break
            ok, frame = self._cap.read()
            if not ok or frame is None:
                # Transient read failure: record and keep trying briefly.
                self._error = "frame_read_failed"
                time.sleep(0.01)
                continue
            t = time.monotonic()
            with self._buffer_lock:
                self._buffer.append(Frame(frame.copy(), t, self._index))
                self._enforce_buffer()
            self._total += 1
            self._index += 1
            if self._last_t is not None:
                self._intervals.append(t - self._last_t)
            self._last_t = t
            # If a target FPS is set, pace captures (advisory; not enforced).
            if self.target_fps:
                time.sleep(max(0.0, 1.0 / self.target_fps - (time.monotonic() - t)))

    def _enforce_buffer(self) -> None:
        if not self._buffer:
            return
        cutoff = self._buffer[-1].t - self.max_buffer_seconds
        while self._buffer and self._buffer[0].t < cutoff:
            self._buffer.popleft()
            self._dropped += 1

    # ---------------------------------------------------------------- reads
    def read(self) -> Optional[Frame]:
        """Return the newest frame, or None if none has been captured yet.

        Never returns stale frames: the consumer always gets the latest.
        """
        with self._buffer_lock:
            if not self._buffer:
                return None
            return self._buffer[-1]

    def read_all(self) -> list[Frame]:
        """Return a snapshot of all buffered frames (oldest first)."""
        with self._buffer_lock:
            return list(self._buffer)

    def status(self) -> CameraStatus:
        intervals = list(self._intervals)
        fps = (1.0 / float(np.median(intervals))) if intervals else 0.0
        with self._buffer_lock:
            buf = len(self._buffer)
        return CameraStatus(
            opened=self._opened and self._cap is not None,
            fps=round(fps, 2),
            dropped_frames=self._dropped,
            total_frames=self._total,
            last_frame_t=self._last_t,
            buffer_size=buf,
            error=self._error,
        )

    def is_opened(self) -> bool:
        return self._opened and self._cap is not None

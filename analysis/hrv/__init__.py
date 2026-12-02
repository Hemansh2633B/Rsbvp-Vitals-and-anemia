"""Heart-rate variability analysis layer (Phase 7).

Computes pulse-rate variability (PRV) metrics from pulse-to-pulse intervals
derived from a valid rPPG signal. PRV is explicitly NOT ECG-derived HRV:
pulse-wave arrival times differ from R-peaks (pulse transit time, respiration
modulation, vascular effects). Metrics are only produced where signal quality
supports them, and no clinical equivalence with ECG-HRV is claimed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

#: Minimum number of inter-beat intervals required for any PRV metric.
MIN_IBI_COUNT = 10
#: Maximum plausible IBI (s) for outlier rejection (40 bpm floor).
MAX_IBI_S = 1.5
#: Minimum plausible IBI (s) for outlier rejection (220 bpm ceiling).
MIN_IBI_S = 0.27


@dataclass
class PRVMetrics:
    """Pulse-rate variability metrics (research, not clinical HRV)."""

    rmssd_ms: Optional[float] = None      # root mean square of successive differences
    sdnn_ms: Optional[float] = None       # standard deviation of NN intervals
    pnn50: Optional[float] = None         # fraction of successive differences > 50 ms
    mean_hr_bpm: Optional[float] = None
    n_intervals: int = 0
    quality_token: str = "not_evaluated"
    rejection_reason: Optional[str] = None
    note: str = ("PRV from rPPG is pulse-rate variability, not ECG-HRV. "
                 "Not clinically equivalent; research use only.")


def ibi_from_waveform(
    waveform: np.ndarray,
    fs: float,
    min_bpm: float = 42.0,
    max_bpm: float = 210.0,
) -> tuple[list[float] | None, Optional[str]]:
    """Derive inter-beat intervals (seconds) from one waveform.

    Returns (ibi_seconds_list, rejection_reason). Uses peak detection on the
    bandpassed waveform; intervals outside the plausible band are rejected.
    """
    from scipy.signal import find_peaks

    if waveform is None or len(waveform) < int(4 * fs):
        return None, "insufficient_samples"

    x = np.asarray([v for v in waveform if v is not None], dtype=float)
    if len(x) < int(4 * fs) or not np.isfinite(x).all():
        return None, "nonfinite_samples"

    x = x - x.mean()
    if np.std(x) < 1e-10:
        return None, "flat_signal"

    min_distance = max(1, int(fs * 60.0 / max_bpm))
    prominence = max(0.35 * np.std(x), 0.15)
    peaks, _ = find_peaks(x, distance=min_distance, prominence=prominence)
    if len(peaks) < 2:
        return None, "fewer_than_two_peaks"

    intervals = np.diff(peaks) / fs
    intervals = intervals[
        (intervals >= MIN_IBI_S) & (intervals <= MAX_IBI_S)
    ]
    if len(intervals) < MIN_IBI_COUNT:
        return None, "insufficient_intervals"

    return [float(v) for v in intervals], None


def compute_prv(ibi_seconds: list[float]) -> PRVMetrics:
    """Compute PRV metrics from inter-beat intervals.

    Returns a :class:`PRVMetrics` with None for any metric that cannot be
    computed (never fabricated).
    """
    if len(ibi_seconds) < MIN_IBI_COUNT:
        return PRVMetrics(
            n_intervals=len(ibi_seconds),
            quality_token="rejected:insufficient_intervals",
            rejection_reason="insufficient_intervals",
        )

    ibi = np.asarray(ibi_seconds, dtype=float) * 1000.0  # to ms
    if not np.isfinite(ibi).all() or len(ibi) < 2:
        return PRVMetrics(
            n_intervals=len(ibi_seconds),
            quality_token="rejected:nonfinite_intervals",
            rejection_reason="nonfinite_intervals",
        )

    diffs = np.diff(ibi)
    rmssd = float(np.sqrt(np.mean(diffs ** 2))) if len(diffs) > 0 else None
    sdnn = float(np.std(ibi, ddof=1)) if len(ibi) > 1 else None
    pnn50 = float(np.mean(np.abs(diffs) > 50.0)) if len(diffs) > 0 else None
    mean_hr = float(60.0 / (np.mean(ibi_seconds))) if np.mean(ibi_seconds) > 0 else None

    return PRVMetrics(
        rmssd_ms=rmssd,
        sdnn_ms=sdnn,
        pnn50=pnn50,
        mean_hr_bpm=mean_hr,
        n_intervals=int(len(ibi_seconds)),
        quality_token="ok",
        rejection_reason=None,
    )

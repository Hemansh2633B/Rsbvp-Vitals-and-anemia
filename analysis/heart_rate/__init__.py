"""Heart-rate analysis layer (Phase 7).

Estimates heart rate from valid rPPG signals, tracks temporal stability, and
records method + confidence information. Comparison with reference measurements
is delegated to the benchmark/metrics layer; this module never claims clinical
accuracy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from research.backends.reference_methods import spectral_features


@dataclass
class HeartRateEstimate:
    """One HR estimate from a valid rPPG window."""

    bpm: Optional[float]          # None when no valid estimate
    method: str                   # algorithm that produced it
    confidence: Optional[float]   # 0..1 research confidence, None when unknown
    quality_token: str            # signal-quality token from the QA layer
    window_start_s: float
    window_end_s: float
    fs_hz: float
    rejection_reason: Optional[str] = None  # populated when estimate is None


@dataclass
class HeartRateSeries:
    """A sequence of per-window HR estimates for one recording/ROI."""

    recording_id: str
    roi: str
    estimates: list[HeartRateEstimate] = field(default_factory=list)


def estimate_hr_from_waveform(
    waveform: np.ndarray,
    fs: float,
    method: str = "hann-periodogram",
    min_bpm: float = 42.0,
    max_bpm: float = 210.0,
) -> tuple[Optional[float], Optional[float], Optional[float], Optional[str]]:
    """Estimate HR (bpm) from one waveform.

    Returns (bpm, confidence, peak_fraction, rejection_reason).
    confidence is a research heuristic (spectral concentration), not a
    calibrated clinical score. rejection_reason is set when no estimate can
    be made; bpm is None in that case.
    """
    if waveform is None or len(waveform) < max(8, int(4 * fs)):
        return None, None, None, "insufficient_samples"

    finite = np.asarray([v for v in waveform if v is not None], dtype=float)
    if len(finite) < max(8, int(4 * fs)) or not np.isfinite(finite).all():
        return None, None, None, "nonfinite_samples"

    bpm, peak_fraction, snr_db, separation_ratio = spectral_features(
        finite, fs, min_hz=min_bpm / 60.0, max_hz=max_bpm / 60.0
    )

    if bpm is None:
        return None, None, None, "no_spectral_peak"

    # Research confidence: combine concentration, SNR and separation.
    # All are uncalibrated heuristics; document as such.
    conf_parts = []
    if peak_fraction is not None:
        conf_parts.append(min(1.0, peak_fraction / 0.4))
    if snr_db is not None:
        conf_parts.append(min(1.0, snr_db / 10.0))
    if separation_ratio is not None:
        conf_parts.append(min(1.0, (separation_ratio - 1.0) / 3.0))
    confidence = float(float(np.mean(conf_parts)) if conf_parts else None)

    rejection_reason = None
    if peak_fraction is not None and peak_fraction < 0.20:
        rejection_reason = "low_concentration"
    elif snr_db is not None and snr_db < 3.0:
        rejection_reason = "low_snr"

    return float(bpm), confidence, peak_fraction, rejection_reason


def stability_of_series(
    estimates: list[HeartRateEstimate],
) -> dict[str, Optional[float]]:
    """Temporal stability of a series of accepted HR estimates.

    Returns median, MAD, spread (max-min), and a stable flag. Overlapping
    windows are correlated, so this is descriptive only -- not independent
    evidence.
    """
    values = [e.bpm for e in estimates if e.bpm is not None]
    if len(values) == 0:
        return {"median_bpm": None, "mad_bpm": None, "spread_bpm": None,
                "n": 0, "stable": None}
    arr = np.asarray(values, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    spread = float(arr.max() - arr.min())
    # Stable when spread is modest relative to the measurement band.
    stable = bool(spread <= 8.0 and (mad is None or mad <= 4.0))
    return {
        "median_bpm": median,
        "mad_bpm": mad,
        "spread_bpm": spread,
        "n": int(len(values)),
        "stable": stable,
    }

"""Respiration analysis layer (Phase 7).

Investigates validated respiration-extraction methods from rPPG signals and
reports limitations. No respiration estimate is presented as validated or
clinical; all outputs carry an explicit ``experimental`` flag and limitation
notes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from research.backends.reference_methods import spectral_features


@dataclass
class RespirationEstimate:
    """One respiration-rate estimate (experimental, unvalidated)."""

    brpm: Optional[float] = None    # breaths per minute, None when unavailable
    method: str = ""                # extraction method name
    experimental: bool = True       # always True: not a validated measurement
    quality_token: str = "not_evaluated"
    rejection_reason: Optional[str] = None
    window_start_s: float = 0.0
    window_end_s: float = 0.0
    fs_hz: float = 0.0
    limitations: str = (
        "Respiration from camera rPPG is indirect (via pulse-amplitude or "
        "inter-beat-interval modulation), confounded by motion and by the "
        "pulse estimate itself. Not validated against a respiratory reference."
    )


def estimate_rr_from_waveform(
    waveform: np.ndarray,
    fs: float,
    min_brpm: float = 6.0,
    max_brpm: float = 60.0,
    method: str = "hann-periodogram-amplitude",
) -> RespirationEstimate:
    """Estimate respiration rate from an rPPG waveform (experimental).

    Uses slow amplitude modulation of the pulse waveform as a proxy for
    respiration. This is an unvalidated research heuristic.
    """
    est = RespirationEstimate(
        method=method,
        window_start_s=0.0,
        window_end_s=0.0,
        fs_hz=fs,
    )

    if waveform is None or len(waveform) < int(8 * fs):
        est.rejection_reason = "insufficient_samples"
        est.quality_token = "rejected:insufficient_samples"
        return est

    x = np.asarray([v for v in waveform if v is not None], dtype=float)
    if len(x) < int(8 * fs) or not np.isfinite(x).all():
        est.rejection_reason = "nonfinite_samples"
        est.quality_token = "rejected:nonfinite_samples"
        return est

    # Amplitude envelope via short-window RMS (respiration proxy).
    win = max(4, int(round(fs * 2.0)))
    envelope = np.array([
        float(np.sqrt(np.mean(x[i:i + win] ** 2)))
        for i in range(0, len(x) - win + 1, max(1, win // 2))
    ])
    if len(envelope) < 8:
        est.rejection_reason = "insufficient_envelope_samples"
        est.quality_token = "rejected:insufficient_envelope_samples"
        return est

    env_fs = fs / float(win // 2)
    bpm, peak_fraction, snr_db, separation_ratio = spectral_features(
        envelope, env_fs,
        min_hz=min_brpm / 60.0, max_hz=max_brpm / 60.0,
    )

    if bpm is None:
        est.rejection_reason = "no_spectral_peak"
        est.quality_token = "rejected:no_spectral_peak"
        return est

    est.brpm = float(bpm)
    est.quality_token = "ok"
    est.rejection_reason = None
    return est

"""Phase 7: HRV (PRV) analysis tests."""
import numpy as np
import pytest

from analysis.hrv import compute_prv, ibi_from_waveform


def test_compute_prv_insufficient_intervals():
    m = compute_prv([0.8, 0.82, 0.79])  # only 3 intervals
    assert m.n_intervals == 3
    assert m.rmssd_ms is None
    assert m.rejection_reason == "insufficient_intervals"
    assert m.quality_token == "rejected:insufficient_intervals"


def test_compute_prv_ok():
    # 60 bpm => 1.0 s intervals with small variation
    ibi = [1.0, 1.02, 0.98, 1.01, 0.99, 1.0, 1.03, 0.97, 1.0, 1.0] * 2
    m = compute_prv(ibi)
    assert m.n_intervals == 20
    assert m.rmssd_ms is not None
    assert m.rmssd_ms > 0
    assert m.sdnn_ms is not None
    assert m.quality_token == "ok"
    assert m.rejection_reason is None


def test_compute_prv_nonfinite():
    m = compute_prv([1.0, float("nan"), 1.0] * 5)
    assert m.rejection_reason == "nonfinite_intervals"
    assert m.quality_token == "rejected:nonfinite_intervals"


def test_ibi_from_waveform_clean():
    fs = 30.0
    t = np.arange(900) / fs
    wave = (np.sin(2 * np.pi * 1.0 * t) * 0.1 + 1.0)
    ibi, reason = ibi_from_waveform(wave, fs)
    assert ibi is not None
    assert reason is None
    assert len(ibi) >= 10
    # intervals around 1.0 s (60 bpm)
    assert 0.8 < np.median(ibi) < 1.2


def test_ibi_from_waveform_flat():
    fs = 30.0
    ibi, reason = ibi_from_waveform(np.ones(900), fs)
    assert ibi is None
    assert reason in ("flat_signal", "fewer_than_two_peaks")

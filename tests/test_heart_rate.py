"""Phase 7: heart-rate analysis tests."""
import numpy as np
import pytest

from analysis.heart_rate import (
    HeartRateEstimate,
    HeartRateSeries,
    estimate_hr_from_waveform,
    stability_of_series,
)


def test_estimate_hr_clean_sine():
    fs = 30.0
    t = np.arange(600) / fs
    # 60 bpm = 1 Hz pulse
    wave = (np.sin(2 * np.pi * 1.0 * t) * 0.1 + 1.0).tolist()
    bpm, conf, peak_frac, reason = estimate_hr_from_waveform(np.array(wave), fs)
    assert bpm is not None
    assert 55 < bpm < 65, f"expected ~60 bpm, got {bpm}"
    assert reason is None


def test_estimate_hr_insufficient_samples():
    fs = 30.0
    bpm, conf, peak_frac, reason = estimate_hr_from_waveform(
        np.array([1.0, 2.0, 3.0]), fs)
    assert bpm is None
    assert reason == "insufficient_samples"


def test_estimate_hr_nonfinite():
    fs = 30.0
    # 600 samples (>= 4*fs=120) with one NaN -> nonfinite_samples
    wave = np.ones(600)
    wave[100] = float("nan")
    bpm, conf, peak_frac, reason = estimate_hr_from_waveform(wave, fs)
    assert bpm is None
    assert reason == "nonfinite_samples"


def test_estimate_hr_flat_signal():
    fs = 30.0
    wave = np.ones(600)
    bpm, conf, peak_frac, reason = estimate_hr_from_waveform(wave, fs)
    assert bpm is None
    assert reason == "no_spectral_peak"


def test_estimate_hr_confidence_range():
    fs = 30.0
    t = np.arange(600) / fs
    wave = (np.sin(2 * np.pi * 1.0 * t) * 0.1 + 1.0).tolist()
    bpm, conf, peak_frac, reason = estimate_hr_from_waveform(np.array(wave), fs)
    assert bpm is not None
    assert conf is None or (0.0 <= conf <= 1.0)


def test_stability_of_series_empty():
    s = stability_of_series([])
    assert s["median_bpm"] is None
    assert s["n"] == 0
    assert s["stable"] is None


def test_stability_of_series_stable():
    ests = [HeartRateEstimate(bpm=70.0, method="POS", confidence=0.8,
                              quality_token="ok", window_start_s=0.0,
                              window_end_s=12.0, fs_hz=30.0),
            HeartRateEstimate(bpm=71.0, method="POS", confidence=0.8,
                              quality_token="ok", window_start_s=12.0,
                              window_end_s=24.0, fs_hz=30.0),
            HeartRateEstimate(bpm=69.0, method="POS", confidence=0.8,
                              quality_token="ok", window_start_s=24.0,
                              window_end_s=36.0, fs_hz=30.0)]
    s = stability_of_series(ests)
    assert s["n"] == 3
    assert s["stable"] is True
    assert abs(s["median_bpm"] - 70.0) < 1.0

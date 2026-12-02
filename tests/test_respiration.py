"""Phase 7: respiration analysis tests (experimental, unvalidated)."""
import numpy as np
import pytest

from analysis.respiration import estimate_rr_from_waveform


def test_estimate_rr_insufficient_samples():
    est = estimate_rr_from_waveform(np.array([1.0, 2.0, 3.0]), 30.0)
    assert est.brpm is None
    assert est.experimental is True
    assert est.rejection_reason == "insufficient_samples"


def test_estimate_rr_clean_modulated_envelope():
    fs = 30.0
    t = np.arange(1800) / fs
    # Pulse at 1 Hz with slow amplitude modulation at 0.25 Hz (15 brpm)
    pulse = np.sin(2 * np.pi * 1.0 * t)
    envelope = 1.0 + 0.1 * np.sin(2 * np.pi * 0.25 * t)
    wave = (pulse * envelope + 1.0)
    est = estimate_rr_from_waveform(wave, fs)
    assert est.experimental is True
    # Respiration estimate may or may not be detected; just check it's sane
    if est.brpm is not None:
        assert 6 < est.brpm < 60
    assert "not validated" in est.limitations.lower()


def test_estimate_rr_flat_signal():
    est = estimate_rr_from_waveform(np.ones(900), 30.0)
    assert est.brpm is None
    assert est.rejection_reason in ("insufficient_envelope_samples",
                                     "no_spectral_peak")

"""Phase 7: session aggregation tests."""
from analysis.aggregation import aggregate_session
from analysis.heart_rate import HeartRateEstimate


def _est(bpm, quality="ok", rejection=None):
    return HeartRateEstimate(
        bpm=bpm, method="POS", confidence=0.8,
        quality_token=quality,
        window_start_s=0.0, window_end_s=12.0, fs_hz=30.0,
        rejection_reason=rejection,
    )


def test_aggregate_sufficient_agreeing():
    ests = [_est(70.0), _est(71.0), _est(69.0), _est(70.5), _est(70.0),
            _est(70.2)]
    r = aggregate_session("rec", "forehead", ests, min_accepted=5)
    assert r.available is True
    assert r.consensus_bpm is not None
    assert abs(r.consensus_bpm - 70.0) < 1.0
    assert r.n_accepted == 6
    assert r.n_rejected == 0
    assert r.consensus_method == "median-of-accepted"


def test_aggregate_insufficient_windows():
    ests = [_est(70.0), _est(71.0)]  # only 2 < min_accepted 5
    r = aggregate_session("rec", "forehead", ests, min_accepted=5)
    assert r.available is False
    assert r.consensus_bpm is None
    assert r.insufficient_reason is not None
    assert "need >= 5" in r.insufficient_reason


def test_aggregate_disagreement():
    ests = [_est(70.0), _est(71.0), _est(70.5), _est(70.0),
            _est(95.0), _est(96.0)]  # spread > 12 bpm
    r = aggregate_session("rec", "forehead", ests, min_accepted=5,
                          agreement_bpm=12.0)
    assert r.available is False
    assert r.consensus_bpm is None
    assert "spread" in r.insufficient_reason


def test_aggregate_rejected_counted():
    ests = [_est(70.0), _est(None, quality="rejected:nonfinite_samples",
                       rejection="nonfinite_samples"),
            _est(None, quality="unavailable:no_spectral_peak",
                 rejection="no_spectral_peak"),
            _est(71.0), _est(69.0), _est(70.0)]
    r = aggregate_session("rec", "forehead", ests, min_accepted=5)
    assert r.n_rejected == 2
    assert r.n_accepted == 4  # below min_accepted 5
    assert r.available is False
    assert r.rejection_reasons.get("nonfinite_samples") == 1
    assert r.rejection_reasons.get("no_spectral_peak") == 1


def test_aggregate_low_quality_not_rejected():
    ests = [_est(70.0, quality="low_quality:low_snr_3.1db"),
            _est(71.0, quality="ok"), _est(69.0, quality="ok"),
            _est(70.5, quality="ok"), _est(70.0, quality="ok"),
            _est(70.2, quality="ok")]
    r = aggregate_session("rec", "forehead", ests, min_accepted=5)
    assert r.n_low_quality == 1
    assert r.n_accepted == 5
    assert r.available is True

"""Phase 5: signal quality subsystem tests."""
import pytest

from analysis.signal_quality import (
    SignalQualityAssessor, QualityConfig, QualityVerdict,
    REASON_FACE_NOT_DETECTED, REASON_ROI_LOST,
    REASON_INSUFFICIENT_FRAMES, REASON_WARMING_UP,
    REASON_EXCESSIVE_MOTION, REASON_LOW_CONCENTRATION,
    REASON_LOW_SNR, REASON_ESTIMATOR_DISAGREEMENT,
)


def _base_kwargs():
    return dict(
        face_detected=True,
        frame_count=360,  # 12 s at 30 Hz
        timestamps=list(i / 30.0 for i in range(360)),
        roi_valid={"forehead": True, "left_cheek": True, "right_cheek": True},
        motion_score=0.2,
        spectral={
            "peak_fraction": 0.35,
            "snr_db": 8.0,
            "separation_ratio": 5.0,
        },
        estimator_agreements={},
        candidate_bpm=70.0,
        trustworthy_estimators=[69.0, 70.0, 71.0],
        acquisition_ok=True,
        roi_coverage={"forehead": 0.8, "left_cheek": 0.7, "right_cheek": 0.7},
        duration_seconds=12.0,
    )


def test_valid_window_all_pass():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**_base_kwargs())
    assert v.status == "valid"
    assert v.reasons == []
    assert all(c.status == "pass" for c in v.concepts.values())


def test_face_not_detected():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(), "face_detected": False})
    assert v.status == REASON_FACE_NOT_DETECTED
    assert v.concepts["face_tracking"].status == "fail"
    assert REASON_FACE_NOT_DETECTED in v.reasons


def test_roi_lost():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(),
                                  "roi_valid": {"forehead": True,
                                                "left_cheek": False,
                                                "right_cheek": True}})
    assert v.status == REASON_ROI_LOST
    assert v.concepts["roi_extraction"].status == "fail"


def test_warming_up():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(), "duration_seconds": 5.0})
    assert v.status == REASON_WARMING_UP


def test_insufficient_frames():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(), "frame_count": 5})
    assert v.status == REASON_INSUFFICIENT_FRAMES


def test_excessive_motion():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(), "motion_score": 0.9})
    assert v.status == REASON_EXCESSIVE_MOTION


def test_low_concentration():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(),
                                  "spectral": {"peak_fraction": 0.1,
                                               "snr_db": 8.0,
                                               "separation_ratio": 5.0}})
    assert v.status == REASON_LOW_CONCENTRATION


def test_low_snr():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(),
                                  "spectral": {"peak_fraction": 0.35,
                                               "snr_db": 1.0,
                                               "separation_ratio": 5.0}})
    assert v.status == REASON_LOW_SNR


def test_estimator_disagreement():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(),
                                  "trustworthy_estimators": [60.0, 80.0]})
    assert v.status == REASON_ESTIMATOR_DISAGREEMENT


def test_rejection_telemetry():
    assessor = SignalQualityAssessor()
    assessor.assess_window(**{**_base_kwargs(), "face_detected": False})
    assessor.assess_window(**{**_base_kwargs(), "motion_score": 0.9})
    telemetry = assessor.rejection_telemetry()
    assert telemetry.get("face_not_detected", 0) >= 1
    assert telemetry.get("excessive_motion", 0) >= 1


def test_missing_values_none_not_zero():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**_base_kwargs())
    for key, score in v.scores.items():
        if score is not None:
            assert isinstance(score, (int, float))
    # scores that are absent are None, never 0 or fabricated
    assert v.scores.get("estimator_spread_bpm") is not None
    assert v.scores.get("candidate_bpm") == 70.0


def test_configurable_thresholds():
    config = QualityConfig(max_motion_score=0.5, min_snr_db=10.0)
    assessor = SignalQualityAssessor(config=config)
    # motion_score 0.6 > 0.5 threshold -> fail
    v = assessor.assess_window(**{**_base_kwargs(), "motion_score": 0.6})
    assert v.status == REASON_EXCESSIVE_MOTION
    # snr_db 8.0 < 10.0 threshold -> fail
    v2 = assessor.assess_window(**{**_base_kwargs(),
                                    "spectral": {"peak_fraction": 0.35,
                                                 "snr_db": 8.0,
                                                 "separation_ratio": 5.0}})
    assert v2.status == REASON_LOW_SNR


def test_concepts_six_expected():
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**_base_kwargs())
    expected = {
        "face_tracking", "roi_extraction", "temporal_acquisition",
        "pulse_signal", "algorithm_agreement", "availability",
    }
    assert set(v.concepts.keys()) == expected


def test_no_fabricated_measurements():
    """Missing spectral data -> None scores, rejection reason, not zero."""
    assessor = SignalQualityAssessor()
    v = assessor.assess_window(**{**_base_kwargs(),
                                  "spectral": {"peak_fraction": None,
                                               "snr_db": None,
                                               "separation_ratio": None}})
    assert v.status != "valid"
    assert v.scores["peak_fraction"] is None
    assert v.scores["snr_db"] is None
    assert v.scores["separation_ratio"] is None

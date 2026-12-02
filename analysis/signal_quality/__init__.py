"""Independent signal-quality subsystem (Phase 5).

Configurable quality gating with explicit rejection reasons. Thresholds are
research heuristics that must be justified by experiment (documented in
docs/BASELINE_BENCHMARKS.md), not arbitrary hardcoded values.

Six quality concepts (mirroring gui/rppg_core/quality.py QUALITY_CONCEPTS):
  face_tracking, roi_extraction, temporal_acquisition, pulse_signal,
  algorithm_agreement, availability

Each concept is pass | fail | not_evaluated. Missing values are None, never
zero. Agreement is never equated with accuracy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

#: Default thresholds (research heuristics, to be justified by experiment).
DEFAULT_THRESHOLDS = {
    #: Minimum seconds of usable trace before HR estimation is attempted.
    "min_duration_seconds": 8.0,
    #: Minimum number of estimators that must pass reliability threshold.
    "min_trustworthy_estimators": 2,
    #: Maximum spread (bpm) between trustworthy estimators.
    "max_estimator_spread_bpm": 12.0,
    #: Candidate must be within this many bpm of every trustworthy estimate.
    "candidate_agreement_bpm": 12.0,
    #: Candidate must be within half this many bpm of at least one estimate.
    "candidate_near_estimator_bpm": 6.0,
    #: Spectral peak concentration threshold (peak / passband total).
    "min_spectral_concentration": 0.20,
    #: Spectral SNR threshold (dB).
    "min_snr_db": 3.0,
    #: Spectral separation threshold (peak vs best competitor).
    "min_separation_ratio": 1.5,
    #: Maximum motion score (0-1) before excessive_motion rejection.
    "max_motion_score": 0.8,
    #: Minimum frames required for a window.
    "min_frames": int(8 * 30),  # 8 seconds at 30 Hz
    #: Warming-up threshold: below this many seconds, not yet valid.
    "warming_up_seconds": 10.0,
}

#: Machine-readable rejection reason tokens (charset-safe, extend-only).
REASON_FACE_NOT_DETECTED = "face_not_detected"
REASON_ROI_LOST = "roi_lost"
REASON_INSUFFICIENT_FRAMES = "insufficient_frames"
REASON_IRREGULAR_TIMESTAMPS = "irregular_timestamps"
REASON_WARMING_UP = "warming_up"
REASON_EXCESSIVE_MOTION = "excessive_motion"
REASON_LOW_CONCENTRATION = "low_concentration"
REASON_LOW_SNR = "low_snr"
REASON_WEAK_SEPARATION = "weak_separation"
REASON_ESTIMATOR_DISAGREEMENT = "estimator_disagreement"
REASON_ROI_AGREEMENT = "roi_agreement"
REASON_CANDIDATE_DISAGREEMENT = "candidate_disagreement"
REASON_LOW_SIGNAL_QUALITY = "low_signal_quality"
REASON_ACQUISITION_CLIPPING = "acquisition_clipping"
REASON_ROI_COVERAGE = "roi_coverage"


@dataclass(frozen=True)
class QualityConceptResult:
    """Result for one quality concept: pass | fail | not_evaluated."""

    concept: str
    status: str  # "pass" | "fail" | "not_evaluated"
    reason: Optional[str] = None  # machine-readable token when fail
    detail: Optional[str] = None  # human-readable explanation


@dataclass(frozen=True)
class QualityVerdict:
    """Overall quality verdict for one window.

    ``status`` is "valid" only when all concepts pass. Otherwise it is the
    first failing concept's rejection token. Missing values are None, never
    zero or fabricated.
    """

    status: str  # "valid" | "<rejection_reason>"
    concepts: dict[str, QualityConceptResult]
    reasons: list[str]  # all machine-readable rejection codes that fired
    scores: dict[str, Optional[float]]  # honest numeric summaries (None if missing)


@dataclass
class QualityConfig:
    """Configurable quality thresholds. All values documented as heuristics."""

    min_duration_seconds: float = DEFAULT_THRESHOLDS["min_duration_seconds"]
    min_trustworthy_estimators: int = DEFAULT_THRESHOLDS[
        "min_trustworthy_estimators"]
    max_estimator_spread_bpm: float = DEFAULT_THRESHOLDS[
        "max_estimator_spread_bpm"]
    candidate_agreement_bpm: float = DEFAULT_THRESHOLDS[
        "candidate_agreement_bpm"]
    candidate_near_estimator_bpm: float = DEFAULT_THRESHOLDS[
        "candidate_near_estimator_bpm"]
    min_spectral_concentration: float = DEFAULT_THRESHOLDS[
        "min_spectral_concentration"]
    min_snr_db: float = DEFAULT_THRESHOLDS["min_snr_db"]
    min_separation_ratio: float = DEFAULT_THRESHOLDS["min_separation_ratio"]
    max_motion_score: float = DEFAULT_THRESHOLDS["max_motion_score"]
    min_frames: int = DEFAULT_THRESHOLDS["min_frames"]
    warming_up_seconds: float = DEFAULT_THRESHOLDS["warming_up_seconds"]


class SignalQualityAssessor:
    """Independent signal-quality assessment for one window.

    Evaluates the six quality concepts hierarchically. Stops at the first
    failing concept but records all applicable rejection reasons.
    """

    def __init__(self, config: Optional[QualityConfig] = None) -> None:
        self.config = config or QualityConfig()
        self._telemetry: dict[str, int] = {}

    # ------------------------------------------------------------------ public
    def assess_window(
        self,
        *,
        face_detected: bool,
        frame_count: int,
        timestamps: list[float],
        roi_valid: dict[str, bool],
        motion_score: float,
        spectral: dict[str, Optional[float]],
        estimator_agreements: dict[str, float],
        candidate_bpm: Optional[float],
        trustworthy_estimators: list[float],
        acquisition_ok: bool,
        roi_coverage: dict[str, float],
        duration_seconds: float,
    ) -> QualityVerdict:
        """Assess one window's quality.

        Parameters are all explicit inputs; nothing is inferred or fabricated.
        Returns a :class:`QualityVerdict` with status, per-concept results,
        rejection reasons, and honest scores.
        """
        concepts: dict[str, QualityConceptResult] = {}
        reasons: list[str] = []
        scores: dict[str, Optional[float]] = {}

        # --- 1. face_tracking ---
        face_pass = face_detected
        concepts["face_tracking"] = QualityConceptResult(
            concept="face_tracking",
            status="pass" if face_pass else "fail",
            reason=None if face_pass else REASON_FACE_NOT_DETECTED,
            detail="Face detected in window" if face_pass
            else "No face detected during window",
        )
        if not face_pass:
            reasons.append(REASON_FACE_NOT_DETECTED)
            return self._verdict(
                REASON_FACE_NOT_DETECTED, concepts, reasons, scores)

        # --- 2. roi_extraction ---
        rois_pass = all(roi_valid.values()) if roi_valid else False
        roi_coverage_ok = all(
            v is not None and v > 0.0 for v in roi_coverage.values()
        ) if roi_coverage else False
        concepts["roi_extraction"] = QualityConceptResult(
            concept="roi_extraction",
            status="pass" if (rois_pass and roi_coverage_ok) else "fail",
            reason=None if (rois_pass and roi_coverage_ok)
            else REASON_ROI_LOST,
            detail="All ROIs valid with coverage" if (rois_pass and roi_coverage_ok)
            else "ROI lost or no coverage",
        )
        if not (rois_pass and roi_coverage_ok):
            reasons.append(REASON_ROI_LOST)
            return self._verdict(
                REASON_ROI_LOST, concepts, reasons, scores)

        # --- 3. temporal_acquisition ---
        timestamps_ok = self._check_timestamps(timestamps)
        frames_ok = frame_count >= self.config.min_frames
        duration_ok = duration_seconds >= self.config.min_duration_seconds
        warming = 0 < duration_seconds < self.config.warming_up_seconds
        temporal_pass = timestamps_ok and frames_ok and duration_ok and not warming
        concept_reason: Optional[str] = None
        if not timestamps_ok:
            concept_reason = REASON_IRREGULAR_TIMESTAMPS
        elif not frames_ok:
            concept_reason = REASON_INSUFFICIENT_FRAMES
        elif warming:
            concept_reason = REASON_WARMING_UP
        elif not duration_ok:
            concept_reason = REASON_INSUFFICIENT_FRAMES
        concepts["temporal_acquisition"] = QualityConceptResult(
            concept="temporal_acquisition",
            status="pass" if temporal_pass else "fail",
            reason=concept_reason,
            detail="Timestamps regular, sufficient frames" if temporal_pass
            else f"Temporal issue: {concept_reason or 'unknown'}",
        )
        scores["duration_seconds"] = duration_seconds
        scores["frame_count"] = float(frame_count)
        if concept_reason:
            reasons.append(concept_reason)
            return self._verdict(
                concept_reason, concepts, reasons, scores)

        # --- 4. pulse_signal (motion + spectral quality) ---
        motion_pass = motion_score <= self.config.max_motion_score
        peak_fraction = spectral.get("peak_fraction")
        snr_db = spectral.get("snr_db")
        separation_ratio = spectral.get("separation_ratio")
        spectral_failures: list[str] = []
        if peak_fraction is None:
            spectral_failures.append("no_spectral_peak")
        elif peak_fraction < self.config.min_spectral_concentration:
            spectral_failures.append(REASON_LOW_CONCENTRATION)
        if snr_db is None or snr_db < self.config.min_snr_db:
            spectral_failures.append(REASON_LOW_SNR)
        if separation_ratio is not None and \
                separation_ratio < self.config.min_separation_ratio:
            spectral_failures.append(REASON_WEAK_SEPARATION)
        pulse_failures = []
        if not motion_pass:
            pulse_failures.append(REASON_EXCESSIVE_MOTION)
        pulse_failures.extend(spectral_failures)
        pulse_pass = len(pulse_failures) == 0
        concepts["pulse_signal"] = QualityConceptResult(
            concept="pulse_signal",
            status="pass" if pulse_pass else "fail",
            reason=pulse_failures[0] if pulse_failures else None,
            detail=("Pulse signal quality OK" if pulse_pass
                    else "; ".join(pulse_failures)),
        )
        scores["motion_score"] = motion_score
        scores["peak_fraction"] = peak_fraction
        scores["snr_db"] = snr_db
        scores["separation_ratio"] = separation_ratio
        reasons.extend(pulse_failures)
        if pulse_failures:
            return self._verdict(
                pulse_failures[0], concepts, reasons, scores)

        # --- 6. algorithm_agreement ---
        estimators = trustworthy_estimators
        agreement_pass = True
        agreement_reason: Optional[str] = None
        if len(estimators) < self.config.min_trustworthy_estimators:
            agreement_pass = False
            agreement_reason = REASON_LOW_SIGNAL_QUALITY
        elif len(estimators) >= 2:
            spread = max(estimators) - min(estimators)
            if spread > self.config.max_estimator_spread_bpm:
                agreement_pass = False
                agreement_reason = REASON_ESTIMATOR_DISAGREEMENT
        scores["estimator_spread_bpm"] = (
            max(estimators) - min(estimators) if len(estimators) >= 2 else None)
        scores["n_trustworthy_estimators"] = float(len(estimators))
        concepts["algorithm_agreement"] = QualityConceptResult(
            concept="algorithm_agreement",
            status="pass" if agreement_pass else "fail",
            reason=agreement_reason,
            detail="Estimators agree" if agreement_pass
            else (agreement_reason or "unknown"),
        )
        if not agreement_pass:
            reasons.append(agreement_reason or REASON_LOW_SIGNAL_QUALITY)
            return self._verdict(
                agreement_reason or REASON_LOW_SIGNAL_QUALITY,
                concepts, reasons, scores)

        # --- 7. availability (candidate check) ---
        candidate_pass = True
        candidate_reason: Optional[str] = None
        if candidate_bpm is not None and estimators:
            within_all = all(
                abs(candidate_bpm - e) <= self.config.candidate_agreement_bpm
                for e in estimators)
            near_one = any(
                abs(candidate_bpm - e) <=
                self.config.candidate_near_estimator_bpm
                for e in estimators)
            if not (within_all and near_one):
                candidate_pass = False
                candidate_reason = REASON_CANDIDATE_DISAGREEMENT
        concepts["availability"] = QualityConceptResult(
            concept="availability",
            status="pass" if candidate_pass else "fail",
            reason=candidate_reason,
            detail="Candidate supported by estimators" if candidate_pass
            else (candidate_reason or "unknown"),
        )
        scores["candidate_bpm"] = candidate_bpm
        if not candidate_pass:
            reasons.append(candidate_reason or REASON_CANDIDATE_DISAGREEMENT)
            return self._verdict(
                candidate_reason or REASON_CANDIDATE_DISAGREEMENT,
                concepts, reasons, scores)

        # All concepts pass.
        self._record_telemetry([])
        return QualityVerdict(
            status="valid", concepts=concepts, reasons=[],
            scores=scores)

    # ------------------------------------------------------------------ helpers
    def _verdict(
        self,
        status: str,
        concepts: dict[str, QualityConceptResult],
        reasons: list[str],
        scores: dict[str, Optional[float]],
    ) -> QualityVerdict:
        self._record_telemetry(reasons)
        return QualityVerdict(
            status=status, concepts=concepts, reasons=list(reasons),
            scores=dict(scores))

    def _check_timestamps(self, timestamps: list[float]) -> bool:
        if len(timestamps) < 3:
            return False
        arr = np.asarray(timestamps, dtype=float)
        if not np.all(np.isfinite(arr)):
            return False
        diffs = np.diff(arr)
        if np.any(diffs <= 0):
            return False
        # No gap longer than 1.5x the median interval.
        median_gap = float(np.median(diffs))
        if median_gap <= 0:
            return False
        if np.any(diffs > 1.5 * median_gap):
            return False
        return True

    def _record_telemetry(self, reasons: list[str]) -> None:
        for reason in reasons:
            bucket = reason.split(":", 1)[0] if ":" in reason else reason
            self._telemetry[bucket] = self._telemetry.get(bucket, 0) + 1

    def rejection_telemetry(self) -> dict[str, int]:
        """Return a copy of the rejection-reason bucket counts."""
        return dict(self._telemetry)

    def reset_telemetry(self) -> None:
        self._telemetry = {}


__all__ = [
    "SignalQualityAssessor", "QualityConfig", "QualityVerdict",
    "QualityConceptResult", "DEFAULT_THRESHOLDS",
    "REASON_FACE_NOT_DETECTED", "REASON_ROI_LOST",
    "REASON_INSUFFICIENT_FRAMES", "REASON_IRREGULAR_TIMESTAMPS",
    "REASON_WARMING_UP", "REASON_EXCESSIVE_MOTION",
    "REASON_LOW_CONCENTRATION", "REASON_LOW_SNR", "REASON_WEAK_SEPARATION",
    "REASON_ESTIMATOR_DISAGREEMENT", "REASON_ROI_AGREEMENT",
    "REASON_CANDIDATE_DISAGREEMENT", "REASON_LOW_SIGNAL_QUALITY",
    "REASON_ACQUISITION_CLIPPING", "REASON_ROI_COVERAGE",
]

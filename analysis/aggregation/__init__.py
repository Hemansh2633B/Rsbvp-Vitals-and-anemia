"""Session aggregation layer (Phase 7).

Aggregates accepted windows using documented rules, records accepted/rejected
counts, preserves temporal variation, and never treats repeated windows from
one recording as independent participants. Session result is the
agreement-checked consensus only; ``insufficient`` verdict when too little
evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from analysis.heart_rate import HeartRateEstimate, HeartRateSeries, stability_of_series


@dataclass
class AggregationResult:
    """Result of aggregating one session's window estimates."""

    recording_id: str
    roi: str
    n_windows_total: int
    n_accepted: int
    n_rejected: int
    n_low_quality: int
    consensus_bpm: Optional[float]          # agreement-checked consensus, None if insufficient
    consensus_method: str                    # how consensus was derived
    stability: dict                          # from stability_of_series (descriptive only)
    rejection_reasons: dict[str, int]        # reason bucket -> count
    available: bool                          # True iff consensus_bpm is not None
    insufficient_reason: Optional[str]       # why insufficient, when available is False
    note: str = (
        "Windows from one recording are correlated; n_windows_total is not "
        "an independent-sample count and must not be treated as participants."
    )


def aggregate_session(
    recording_id: str,
    roi: str,
    estimates: list[HeartRateEstimate],
    min_accepted: int = 5,
    agreement_bpm: float = 12.0,
) -> AggregationResult:
    """Aggregate per-window HR estimates into one session result.

    Rules:
      * Accepted = estimate not None and quality_token starts with "ok".
      * Rejected = explicitly rejected/unavailable.
      * Low quality = estimate present but quality_token starts with "low_quality".
      * Consensus = median of accepted estimates when spread <= agreement_bpm
        and n_accepted >= min_accepted; otherwise None with an explicit reason.
      * Stability computed on accepted values (descriptive, overlapping windows
        are correlated).
    """
    accepted: list[HeartRateEstimate] = []
    rejected = 0
    low_quality = 0
    reasons: dict[str, int] = {}

    for e in estimates:
        if e.bpm is None:
            rejected += 1
            bucket = (e.rejection_reason or e.quality_token or "unknown").split(":", 1)[0]
            reasons[bucket] = reasons.get(bucket, 0) + 1
        elif e.quality_token and e.quality_token.startswith("low_quality"):
            low_quality += 1
            bucket = e.quality_token.split(":", 1)[1] if ":" in e.quality_token else e.quality_token
            reasons[bucket] = reasons.get(bucket, 0) + 1
        else:
            accepted.append(e)

    n_total = len(estimates)
    result = AggregationResult(
        recording_id=recording_id,
        roi=roi,
        n_windows_total=n_total,
        n_accepted=len(accepted),
        n_rejected=rejected,
        n_low_quality=low_quality,
        consensus_bpm=None,
        consensus_method="none",
        stability=stability_of_series(accepted),
        rejection_reasons=reasons,
        available=False,
        insufficient_reason=None,
    )

    if len(accepted) < min_accepted:
        result.insufficient_reason = (
            f"only {len(accepted)} accepted window(s), need >= {min_accepted}")
        return result

    values = np.asarray([e.bpm for e in accepted], dtype=float)
    spread = float(values.max() - values.min())
    consensus_bpm = float(np.median(values))

    if spread > agreement_bpm:
        result.consensus_bpm = None
        result.consensus_method = "disagreement"
        result.insufficient_reason = (
            f"accepted-window spread {spread:.1f} bpm exceeds tolerance {agreement_bpm} bpm")
        result.available = False
        return result

    result.consensus_bpm = consensus_bpm
    result.consensus_method = "median-of-accepted"
    result.available = True
    result.insufficient_reason = None
    return result

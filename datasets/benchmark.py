"""Phase 6: research benchmark runner.

Runs a standardized benchmark on a dataset: loads traces + reference via the
dataset adapter, applies subject-independent splits, runs inference per window,
and reports MAE/RMSE/Pearson/BA bias/LoA/failure rate/valid-window %.

No datasets are downloaded here — the operator must supply them under
RSBVP_DATA_ROOT (or per-dataset env vars). Classical methods run before any
neural-method evaluation, per the migration rules.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np

from datasets.splits import make_splits, verify_no_leakage
from engine.integration.inference_service import InferenceService, InferenceRequest
from engine.integration.config_manager import default_inference_config
from research.backends.base import RecordingInput

DEFAULT_WINDOW_SECONDS = 12.0
DEFAULT_STEP_SECONDS = 6.0
DEFAULT_ALGORITHM = "POS"
DEFAULT_ENGINE = "rsbvp_reference"


@dataclass
class WindowResult:
    dataset: str
    subject_id: str
    split: str
    recording_id: str
    window_index: int
    window_start_s: float
    window_duration_s: float
    fs: float
    algorithm: str
    engine: str
    quality_status: str
    rejection_reasons: list[str]
    measurement_available: bool
    estimated_hr_bpm: float | None
    reference_hr_bpm: float | None
    error: float | None  # |estimated - reference| when both present
    mae_contributing: bool  # True iff both present and quality valid

    def as_dict(self) -> dict:
        return {
            "dataset": self.dataset, "subject_id": self.subject_id, "split": self.split,
            "recording_id": self.recording_id, "window_index": self.window_index,
            "window_start_s": self.window_start_s, "window_duration_s": self.window_duration_s,
            "fs": self.fs, "algorithm": self.algorithm, "engine": self.engine,
            "quality_status": self.quality_status,
            "rejection_reasons": self.rejection_reasons,
            "measurement_available": self.measurement_available,
            "estimated_hr_bpm": self.estimated_hr_bpm,
            "reference_hr_bpm": self.reference_hr_bpm,
            "error": self.error, "mae_contributing": self.mae_contributing,
        }


@dataclass
class BenchmarkSummary:
    dataset: str
    algorithm: str
    engine: str
    n_subjects: int
    n_recordings: int
    n_windows: int
    n_windows_with_measurement: int
    n_windows_rejected: int
    valid_window_pct: float
    mae_bpm: float | None
    rmse_bpm: float | None
    pearson_r: float | None
    ba_bias_bpm: float | None
    ba_loa_lower_bpm: float | None
    ba_loa_upper_bpm: float | None
    failure_rate_pct: float
    by_split: dict[str, dict] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "dataset": self.dataset, "algorithm": self.algorithm, "engine": self.engine,
            "n_subjects": self.n_subjects, "n_recordings": self.n_recordings,
            "n_windows": self.n_windows,
            "n_windows_with_measurement": self.n_windows_with_measurement,
            "n_windows_rejected": self.n_windows_rejected,
            "valid_window_pct": self.valid_window_pct,
            "mae_bpm": self.mae_bpm, "rmse_bpm": self.rmse_bpm,
            "pearson_r": self.pearson_r, "ba_bias_bpm": self.ba_bias_bpm,
            "ba_loa_lower_bpm": self.ba_loa_lower_bpm,
            "ba_loa_upper_bpm": self.ba_loa_upper_bpm,
            "failure_rate_pct": self.failure_rate_pct, "by_split": self.by_split,
        }


def _pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    if len(x) < 3:
        return None
    xc = x - x.mean()
    yc = y - y.mean()
    denom = np.sqrt((xc @ xc) * (yc @ yc))
    if denom <= 1e-12:
        return None
    return float((xc @ yc) / denom)


def _bland_altman(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Return (bias, loa_lower, loa_upper) for differences x - y."""
    diff = x - y
    bias = float(np.mean(diff))
    sd = float(np.std(diff, ddof=1)) if len(diff) > 1 else 0.0
    return bias, bias - 1.96 * sd, bias + 1.96 * sd


def run_benchmark(
    dataset: str,
    windows: Iterable[dict],
    *,
    algorithm: str = DEFAULT_ALGORITHM,
    engine: str = DEFAULT_ENGINE,
    window_seconds: float = DEFAULT_WINDOW_SECONDS,
    step_seconds: float = DEFAULT_STEP_SECONDS,
    split_seed: int = 2025,
) -> BenchmarkSummary:
    """Run one benchmark over a list of window dicts.

    Each window dict must contain:
        subject_id, recording_id, window_index, window_start_s,
        window_duration_s, fs, timestamps_s, rois (dict of name->trace),
        reference_hr_bpm (optional float|None)

    Returns a BenchmarkSummary with per-split breakdown.
    """
    service = InferenceService()
    results: list[WindowResult] = []

    # Build subject list for splits
    subjects = sorted({w["subject_id"] for w in windows})
    split_records = make_splits(subjects, dataset, seed=split_seed)
    ok, leak_msg = verify_no_leakage(split_records)
    if not ok:
        raise ValueError(f"split leakage: {leak_msg}")
    subject_to_split = {r.subject_id: r.split for r in split_records}

    for idx, w in enumerate(sorted(windows, key=lambda x: (
        x["subject_id"], x["recording_id"], x.get("window_index", 0)
    ))):
        subj = w["subject_id"]
        rec = w["recording_id"]
        split = subject_to_split.get(subj, "test")

        timestamps = np.asarray(w["timestamps_s"], dtype=float)
        rois = {k: np.asarray(v, dtype=float) for k, v in w["rois"].items()}
        fs = float(w["fs"])

        recording = RecordingInput(
            recording_id=f"{dataset}_{subj}_{rec}",
            timestamps_s=timestamps,
            rois=rois,
            sampling_rate_hz=fs,
        )

        config = default_inference_config(
            algorithm=algorithm,
            engine=engine,
            window_seconds=window_seconds,
            step_seconds=step_seconds,
        )
        req = InferenceRequest(
            recording=recording,
            algorithm=algorithm,
            config=config,
            session_id=f"{dataset}_{subj}_{rec}_bench",
            use_toolbox_subprocess=False,
            toolbox_backend=None,
        )
        resp = service.infer(req)

        # Use the first valid window's record (or aggregate across windows)
        # Each resp.records is per analysis window within this recording.
        for rec_idx, record in enumerate(resp.records):
            est = record.estimated_hr_bpm
            ref = w.get("reference_hr_bpm")
            q_status = record.signal_quality
            q_reasons = list(record.backend_report or {})
            meas_avail = record.measurement_available

            error = None
            mae_contrib = False
            if est is not None and ref is not None and meas_avail:
                error = abs(est - ref)
                if q_status == "valid":
                    mae_contrib = True

            results.append(WindowResult(
                dataset=dataset, subject_id=subj, split=split,
                recording_id=rec, window_index=rec_idx,
                window_start_s=float(record.timestamp_s),
                window_duration_s=float(record.window_duration_s or window_seconds),
                fs=fs, algorithm=algorithm, engine=engine,
                quality_status=q_status, rejection_reasons=list(q_reasons),
                measurement_available=meas_avail,
                estimated_hr_bpm=est, reference_hr_bpm=ref,
                error=error, mae_contributing=mae_contrib,
            ))

    return _summarize(results, dataset, algorithm, engine)


def _summarize(
    results: list[WindowResult], dataset: str, algorithm: str, engine: str
) -> BenchmarkSummary:
    n_windows = len(results)
    n_meas = sum(1 for r in results if r.measurement_available)
    n_rej = sum(1 for r in results if r.quality_status != "valid")
    valid_pct = (100.0 * (n_windows - n_rej) / n_windows) if n_windows else 0.0

    # MAE/RMSE/Pearson on windows where both estimate and reference exist
    paired = [(r.estimated_hr_bpm, r.reference_hr_bpm) for r in results
              if r.estimated_hr_bpm is not None and r.reference_hr_bpm is not None]
    mae = rmse = pearson = None
    if paired:
        e = np.array([p[0] for p in paired])
        r_ = np.array([p[1] for p in paired])
        errs = e - r_
        mae = float(np.mean(np.abs(errs)))
        rmse = float(np.sqrt(np.mean(errs ** 2)))
        pearson = _pearson(e, r_)

    # Bland-Altman on same paired set
    ba_bias = ba_loa_lo = ba_loa_hi = None
    if paired:
        e = np.array([p[0] for p in paired])
        r_ = np.array([p[1] for p in paired])
        ba_bias, ba_loa_lo, ba_loa_hi = _bland_altman(e, r_)

    failure_rate = (100.0 * n_rej / n_windows) if n_windows else 0.0

    subjects = sorted({r.subject_id for r in results})
    recordings = sorted({r.recording_id for r in results})

    by_split: dict[str, dict] = {}
    for split in {"train", "val", "test"}:
        sr = [r for r in results if r.split == split]
        if not sr:
            continue
        s_paired = [(r.estimated_hr_bpm, r.reference_hr_bpm) for r in sr
                    if r.estimated_hr_bpm is not None and r.reference_hr_bpm is not None]
        s_mae = float(np.mean(np.abs(np.array([p[0] for p in s_paired])
                                         - np.array([p[1] for p in s_paired])))) if s_paired else None
        by_split[split] = {
            "n_windows": len(sr),
            "n_with_measurement": sum(1 for r in sr if r.measurement_available),
            "n_rejected": sum(1 for r in sr if r.quality_status != "valid"),
            "mae_bpm": s_mae,
        }

    return BenchmarkSummary(
        dataset=dataset, algorithm=algorithm, engine=engine,
        n_subjects=len(subjects), n_recordings=len(recordings),
        n_windows=n_windows,
        n_windows_with_measurement=n_meas,
        n_windows_rejected=n_rej,
        valid_window_pct=valid_pct,
        mae_bpm=mae, rmse_bpm=rmse, pearson_r=pearson,
        ba_bias_bpm=ba_bias, ba_loa_lower_bpm=ba_loa_lo, ba_loa_upper_bpm=ba_loa_hi,
        failure_rate_pct=failure_rate, by_split=by_split,
    )


def save_benchmark(summary: BenchmarkSummary, results: list[WindowResult], path: str | Path) -> None:
    """Persist benchmark summary + per-window results as JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": summary.as_dict(),
        "results": [r.as_dict() for r in results],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

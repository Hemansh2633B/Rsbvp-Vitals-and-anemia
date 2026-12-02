"""Phase 6: dataset infrastructure tests.

Covers: dataset registry/audit (all blocked without local roots),
subject-independent splits (no leakage, deterministic), benchmark runner.
No datasets are downloaded.
"""
import numpy as np
import pytest

from datasets import audit, readiness_summary, DATASETS
from datasets.splits import (
    make_splits, verify_no_leakage, split_counts, save_splits, load_splits,
)
from datasets.benchmark import run_benchmark, WindowResult


# ---------------------------------------------------------------------------
# Dataset registry / audit
# ---------------------------------------------------------------------------

def test_all_six_datasets_registered():
    assert set(DATASETS.keys()) == {
        "rppg10", "ubfc_rppg", "pure", "mmpd", "scamps", "ibvp",
    }


def test_audit_all_blocked_without_roots():
    statuses = audit(environ={})
    assert len(statuses) == 6
    assert all(not s.ready for s in statuses)
    summary = readiness_summary(statuses)
    assert summary["any_ready"] is False
    assert len(summary["datasets_blocked"]) == 6


def test_audit_blockers_have_intake_paths():
    for s in audit(environ={}):
        # rppg10 is bundled (no blocker needed); all others must have blockers
        if s.key == "rppg10":
            assert s.blocker == "", f"rppg10 should have no blocker, got {s.blocker!r}"
        else:
            assert s.blocker, f"{s.key} has no blocker text"
        assert s.intake, f"{s.key} has no intake path"


def test_rppg10_bundled_not_ready_without_root():
    """rPPG-10 zip exists on disk but is not "ready" until a root is supplied
    and the adapter verifies the unpacked layout."""
    statuses = audit(environ={})
    rppg10 = [s for s in statuses if s.key == "rppg10"][0]
    assert rppg10.ready is False
    assert rppg10.access == "bundled"
    assert DATASETS["rppg10"]["redistributable"] is True


# ---------------------------------------------------------------------------
# Subject-independent splits
# ---------------------------------------------------------------------------

def test_splits_deterministic():
    recs1 = make_splits([f"s{i:02d}" for i in range(1, 31)], "ubfc_rppg", seed=2025)
    recs2 = make_splits([f"s{i:02d}" for i in range(1, 31)], "ubfc_rppg", seed=2025)
    assert [r.as_dict() for r in recs1] == [r.as_dict() for r in recs2]


def test_splits_no_leakage():
    recs = make_splits([f"s{i:02d}" for i in range(1, 31)], "ubfc_rppg", seed=2025)
    ok, msg = verify_no_leakage(recs)
    assert ok is True, msg


def test_splits_every_subject_assigned():
    recs = make_splits([f"s{i:02d}" for i in range(1, 31)], "ubfc_rppg", seed=2025)
    assigned = {r.subject_id for r in recs}
    assert assigned == {f"s{i:02d}" for i in range(1, 31)}


def test_splits_sum_to_100_percent():
    counts = split_counts(make_splits([f"s{i:02d}" for i in range(1, 31)], "ubfc_rppg", seed=2025))
    total = sum(counts["ubfc_rppg"].values())
    assert total == 30


def test_splits_save_load_roundtrip(tmp_path):
    recs = make_splits([f"s{i:02d}" for i in range(1, 11)], "pure", seed=2025)
    p = tmp_path / "splits.json"
    save_splits(recs, p)
    loaded = load_splits(p)
    assert [r.as_dict() for r in loaded] == [r.as_dict() for r in recs]


# ---------------------------------------------------------------------------
# Benchmark runner
# ---------------------------------------------------------------------------

def _make_windows(n_subjects=2, n_per_subject=2, fs=30.0, duration_s=90.0,
                  hr=70.0, seed=42):
    rng = np.random.default_rng(seed)
    windows = []
    for si in range(n_subjects):
        for ri in range(n_per_subject):
            n = int(duration_s * fs)
            t = np.arange(n) / fs
            pulse = np.sin(2 * np.pi * hr / 60 * t)
            noise_r = 0.02 * rng.standard_normal(n)
            noise_g = 0.02 * rng.standard_normal(n)
            noise_b = 0.02 * rng.standard_normal(n)
            rgb = np.stack([
                1.0 + 0.15 * pulse + noise_r,
                1.0 + 0.12 * pulse + noise_g,
                1.0 + 0.10 * pulse + noise_b,
            ], axis=1)
            windows.append({
                "subject_id": f"subj{si:02d}",
                "recording_id": f"rec{ri}",
                "window_index": 0,
                "window_start_s": 0.0,
                "window_duration_s": 12.0,
                "fs": fs,
                "timestamps_s": t,
                "rois": {"forehead": rgb},
                "reference_hr_bpm": hr,
            })
    return windows


def test_benchmark_produces_summary():
    windows = _make_windows()
    summary = run_benchmark("rppg10", windows, algorithm="POS")
    assert summary.n_windows > 0
    assert summary.n_subjects == 2
    assert summary.algorithm == "POS"
    assert summary.engine == "rsbvp_reference"
    assert 0 <= summary.valid_window_pct <= 100
    assert 0 <= summary.failure_rate_pct <= 100


def test_benchmark_has_by_split():
    windows = _make_windows()
    summary = run_benchmark("rppg10", windows, algorithm="POS")
    assert isinstance(summary.by_split, dict)
    for split_data in summary.by_split.values():
        assert "n_windows" in split_data
        assert "n_with_measurement" in split_data
        assert "n_rejected" in split_data


def test_benchmark_missing_reference_no_mae():
    """Windows without reference HR should not contribute to MAE."""
    windows = _make_windows()
    for w in windows:
        w["reference_hr_bpm"] = None
    summary = run_benchmark("rppg10", windows, algorithm="POS")
    assert summary.mae_bpm is None
    assert summary.pearson_r is None


def test_benchmark_multiple_algorithms():
    windows = _make_windows()
    for algo in ["POS", "CHROM", "GREEN"]:
        summary = run_benchmark("rppg10", windows, algorithm=algo)
        assert summary.algorithm == algo
        assert summary.n_windows > 0

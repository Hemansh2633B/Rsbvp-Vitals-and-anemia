"""Phase 6: subject-independent dataset splits with fixed seeds.

Splits are deterministic (seed 2025 by default) and subject-independent: all
recordings from a given subject go entirely into one split (train/val/test).
No subject appears in more than one split, so there is no leakage.

Approximate split ratios (~70/15/15) are applied per dataset, rounded to whole
subjects. Splits are generated once and then frozen — they are never regenerated
after experiments begin, to prevent accidental overfitting to the test split.

Each split record contains: dataset, subject_id, split, recordings (list).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

DEFAULT_SEED = 2025
DEFAULT_RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}


@dataclass
class SplitRecord:
    dataset: str
    subject_id: str
    split: str  # "train" | "val" | "test"
    recordings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "dataset": self.dataset,
            "subject_id": self.subject_id,
            "split": self.split,
            "recordings": self.recordings,
        }


def _subject_key(seed: int, dataset: str, subject_id: str) -> int:
    """Deterministic per-subject hash for shuffle order."""
    h = hashlib.sha256(
        f"{seed}:{dataset}:{subject_id}".encode()
    ).hexdigest()
    return int(h[:8], 16)


def make_splits(
    subjects: Iterable[str],
    dataset: str,
    seed: int = DEFAULT_SEED,
    ratios: dict[str, float] | None = None,
) -> list[SplitRecord]:
    """Create subject-independent splits for one dataset.

    Subjects are shuffled by a deterministic hash (seed + dataset + subject_id),
    then partitioned by cumulative ratio. Every subject's recordings stay
    together in one split.

    Returns a list of SplitRecord, sorted by (split, subject_id).
    """
    ratios = ratios or dict(DEFAULT_RATIOS)
    total = sum(ratios.values())
    if not math.isclose(total, 1.0, rel_tol=1e-9):
        raise ValueError(f"split ratios must sum to 1.0, got {total}")

    subj_list = sorted(set(subjects))
    rng = random.Random(seed)
    # Deterministic shuffle: sort by keyed hash, then apply Fisher-Yates with rng.
    keyed = sorted(subj_list, key=lambda s: _subject_key(seed, dataset, s))
    rng.shuffle(keyed)

    n = len(keyed)
    train_n = int(round(n * ratios["train"]))
    val_n = int(round(n * ratios["val"]))
    # test gets the remainder so all subjects are assigned.
    test_n = n - train_n - val_n
    if test_n < 0:
        # Rounding pushed val past the remainder; shrink val.
        val_n = max(0, n - train_n)
        test_n = 0

    boundaries = {
        "train": (0, train_n),
        "val": (train_n, train_n + val_n),
        "test": (train_n + val_n, n),
    }

    records: list[SplitRecord] = []
    for split_name, (start, end) in boundaries.items():
        for subject_id in keyed[start:end]:
            records.append(
                SplitRecord(
                    dataset=dataset,
                    subject_id=subject_id,
                    split=split_name,
                    recordings=[],  # filled in by caller with actual recording ids
                )
            )
    records.sort(key=lambda r: (r.split, r.subject_id))
    return records


def attach_recordings(
    records: list[SplitRecord],
    recordings_by_subject: dict[tuple[str, str], list[str]],
) -> list[SplitRecord]:
    """Fill in recording lists per (dataset, subject) from a mapping."""
    out: list[SplitRecord] = []
    for r in records:
        key = (r.dataset, r.subject_id)
        recs = recordings_by_subject.get(key, [])
        out.append(
            SplitRecord(
                dataset=r.dataset,
                subject_id=r.subject_id,
                split=r.split,
                recordings=list(recs),
            )
        )
    return out


def save_splits(records: list[SplitRecord], path: str | Path) -> None:
    """Persist splits as JSON so they can be frozen and re-checked."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "seed": DEFAULT_SEED,
        "ratios": DEFAULT_RATIOS,
        "records": [r.as_dict() for r in records],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_splits(path: str | Path) -> list[SplitRecord]:
    """Load previously saved splits from JSON."""
    path = Path(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = [
        SplitRecord(
            dataset=r["dataset"],
            subject_id=r["subject_id"],
            split=r["split"],
            recordings=list(r.get("recordings", [])),
        )
        for r in payload["records"]
    ]
    return records


def split_counts(records: list[SplitRecord]) -> dict[str, dict[str, int]]:
    """Count subjects per (dataset, split)."""
    counts: dict[str, dict[str, int]] = {}
    for r in records:
        counts.setdefault(r.dataset, {})
        counts[r.dataset][r.split] = counts[r.dataset].get(r.split, 0) + 1
    return counts


def verify_no_leakage(records: list[SplitRecord]) -> tuple[bool, str]:
    """Assert no subject appears in more than one split within a dataset."""
    seen: dict[tuple[str, str], str] = {}
    for r in records:
        key = (r.dataset, r.subject_id)
        if key in seen:
            return False, (
                f"subject {r.subject_id!r} in dataset {r.dataset!r} appears in "
                f"both {seen[key]!r} and {r.split!r} splits"
            )
        seen[key] = r.split
    return True, "no subject appears in multiple splits"

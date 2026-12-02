"""MMPD layout verifier.

Expected layout (provider structure):

    $RSBVP_MMPD_ROOT/
        subject1/
            p1_0.mat
            p1_1.mat
            ...
            video/          # rendered images [t, w, h, c] at 320x240
            GT_ppg/         # PPG waveform [t]
            light/          # lighting condition
            motion/         # motion label
            exercise/       # True/False
            skin_color/     # Fitzpatrick 3-6
            gender/         # male/female
        subject2/
            ...
        size.csv            # per-mat-file byte sizes

33 subjects, 660 one-minute videos, 1800 frames each at 30 fps.
PPG ground truth from HKG-07C+ oximeter at 200 Hz, downsampled to 30 Hz.

Source: https://github.com/McJackTang/MMPD_rPPG_dataset
Licence: research use; commercial banned; redistribution restricted.
"""
from __future__ import annotations

import csv
import glob
import os
from pathlib import Path


def adapter(root: Path) -> tuple[bool, dict]:
    """Verify MMPD layout: subjectN/{pN_x.mat, video/, GT_ppg/, ...} + size.csv."""
    root = Path(root)
    if not root.is_dir():
        return False, {"blocker": f"{root} is not a directory"}

    size_csv = root / "size.csv"
    subject_dirs = sorted(glob.glob(str(root / "subject*")))
    if not subject_dirs:
        return False, {
            "blocker": f"no subject* directories under {root}",
            "top_level": [p.name for p in root.iterdir()][:20],
        }

    subjects = []
    missing = []
    for d in subject_dirs:
        dpath = Path(d)
        mats = sorted(glob.glob(str(dpath / "*.mat")))
        video_dir = dpath / "video"
        gt_ppg_dir = dpath / "GT_ppg"
        ok = len(mats) > 0 and video_dir.is_dir() and gt_ppg_dir.is_dir()
        subjects.append({
            "subject": dpath.name,
            "path": dpath.name,
            "n_mat_files": len(mats),
            "video_dir": video_dir.is_dir(),
            "gt_ppg_dir": gt_ppg_dir.is_dir(),
            "complete": ok,
        })
        if not ok:
            missing.append(dpath.name)

    complete = sum(1 for s in subjects if s["complete"])
    total_mats = sum(s["n_mat_files"] for s in subjects)
    size_csv_ok = size_csv.is_file()
    ready = complete > 0 and not missing and size_csv_ok
    return ready, {
        "subjects": subjects,
        "complete_subjects": complete,
        "total_subjects": len(subjects),
        "total_mat_files": total_mats,
        "size_csv_present": size_csv_ok,
        "blocker": (
            f"{len(missing)} subject(s) incomplete; "
            f"{'size.csv missing' if not size_csv_ok else ''}"
        ).strip() or None,
    }

"""SCAMPS layout verifier.

Expected layout (provider structure, partial download):

    $RSBVP_SCAMPS_ROOT/
        scamps_labels_csv/          # CSV labels (60 MB download)
            PXXXXXX.csv  (per-video labels: HR, PPG, BR, RR, etc.)
        scamps_videos_example/      # example videos (~1.2 GB download)
            PXXXXXX/
                RawFrames/  # [c, w, h, t] at 320x240
                Xsub/       # center-cropped face [c, w, h, t]
                skin_mask/
                ...
        PXXXXXX.mat           # full .mat labels (500 MB or 600 GB variants)

2,800 synthetic videos (1.68M frames) with aligned cardiac/respiratory signals.

Source: https://github.com/danmcduff/scampsdataset
Licence: Research Use of Data Agreement v1.0 (non-commercial research).
"""
from __future__ import annotations

import glob
from pathlib import Path


def adapter(root: Path) -> tuple[bool, dict]:
    """Verify SCAMPS layout: labels CSV directory or example video directory."""
    root = Path(root)
    if not root.is_dir():
        return False, {"blocker": f"{root} is not a directory"}

    csv_dir = root / "scamps_labels_csv"
    example_dir = root / "scamps_videos_example"
    mat_files = sorted(glob.glob(str(root / "*.mat")))

    details: dict = {}
    blocker_parts = []

    if csv_dir.is_dir():
        csv_files = sorted(glob.glob(str(csv_dir / "*.csv")))
        details["csv_label_files"] = len(csv_files)
        details["csv_dir"] = str(csv_dir)
    else:
        blocker_parts.append("scamps_labels_csv/ directory not found")

    if example_dir.is_dir():
        video_dirs = sorted(glob.glob(str(example_dir / "P*")))
        details["example_video_dirs"] = len(video_dirs)
        details["example_dir"] = str(example_dir)
    else:
        blocker_parts.append("scamps_videos_example/ directory not found")

    if mat_files:
        details["mat_files"] = len(mat_files)

    if not details and not blocker_parts:
        blocker_parts.append("no recognized SCAMPS content under root")

    ready = bool(details) and not blocker_parts
    blocker = "; ".join(blocker_parts) if blocker_parts else None
    return ready, {**details, "blocker": blocker}

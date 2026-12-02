"""UBFC-rPPG layout verifier.

Expected layout (provider structure):

    $RSBVP_UBFC_ROOT/
        subject1/
            vid.avi
            ground_truth.txt
        subject2/
            vid.avi
            ground_truth.txt
        ...

Dataset 1 ("simple"): 8 subjects, ~16500 frames total.
Dataset 2 ("realistic"): 42 subjects shared for research.

Source: https://sites.google.com/view/ybenezeth/ubfcrppg
Licence: research use; redistribution restricted.
"""
from __future__ import annotations

import glob
import re
from pathlib import Path


def adapter(root: Path) -> tuple[bool, dict]:
    """Verify UBFC-rPPG layout: subjectN/{vid.avi, ground_truth.txt}."""
    root = Path(root)
    if not root.is_dir():
        return False, {"blocker": f"{root} is not a directory"}

    data_dirs = sorted(glob.glob(str(root / "subject*")))
    if not data_dirs:
        return False, {
            "blocker": f"no subject* directories under {root}",
            "top_level": [p.name for p in root.iterdir()][:20],
        }

    subjects = []
    missing = []
    for d in data_dirs:
        dpath = Path(d)
        m = re.search(r"subject(\d+)", dpath.name)
        subj_id = m.group(1) if m else dpath.name
        vid = dpath / "vid.avi"
        gt = dpath / "ground_truth.txt"
        ok = vid.is_file() and gt.is_file()
        subjects.append({
            "subject": subj_id,
            "path": dpath.name,
            "vid_avi": vid.is_file(),
            "ground_truth_txt": gt.is_file(),
            "complete": ok,
        })
        if not ok:
            missing.append(dpath.name)

    complete = sum(1 for s in subjects if s["complete"])
    ready = complete > 0 and not missing
    return ready, {
        "subjects": subjects,
        "complete_subjects": complete,
        "total_subjects": len(subjects),
        "blocker": (
            f"{len(missing)} subject(s) missing vid.avi or ground_truth.txt: "
            f"{', '.join(missing[:5])}{' ...' if len(missing) > 5 else ''}"
        ) if missing else None,
    }

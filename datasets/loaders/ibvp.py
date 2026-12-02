"""iBVP layout verifier.

Expected layout (provider structure):

    $RSBVP_IBVP_ROOT/
        p01_a/
            p01_a_rgb/        # RGB frames (.bmp), 640x480, 30 fps
            p01_a_t/          # thermal frames (.raw), 640x512, 30 fps
            p01_a_bvp.csv     # BVP (filtered PPG, 30 fps), SQ labels
        p01_b/
            ...
        ...

33 participants (32 usable), 4 conditions (a-d), ~3 min each.
PPG from ear clip at 250 Hz, downsampled to 30 fps to match video.

Source: https://github.com/PhysiologicAILab/iBVP-Dataset
Licence: academic research only; signed EULA required; ~400 GB compressed.
"""
from __future__ import annotations

import glob
from pathlib import Path


def adapter(root: Path) -> tuple[bool, dict]:
    """Verify iBVP layout: pii_x/{pii_x_rgb/, pii_x_t/, pii_x_bvp.csv}."""
    root = Path(root)
    if not root.is_dir():
        return False, {"blocker": f"{root} is not a directory"}

    session_dirs = sorted(glob.glob(str(root / "p*_*")))
    if not session_dirs:
        return False, {
            "blocker": f"no p*_* session directories under {root}",
            "top_level": [p.name for p in root.iterdir()][:20],
        }

    sessions = []
    missing = []
    for d in session_dirs:
        dpath = Path(d)
        name = dpath.name
        rgb_dir = dpath / f"{name}_rgb"
        t_dir = dpath / f"{name}_t"
        bvp_csv = dpath / f"{name}_bvp.csv"
        ok = rgb_dir.is_dir() and t_dir.is_dir() and bvp_csv.is_file()
        n_rgb = len(glob.glob(str(rgb_dir / "*"))) if rgb_dir.is_dir() else 0
        n_t = len(glob.glob(str(t_dir / "*"))) if t_dir.is_dir() else 0
        sessions.append({
            "session": name,
            "path": dpath.name,
            "rgb_dir": rgb_dir.is_dir(),
            "thermal_dir": t_dir.is_dir(),
            "bvp_csv": bvp_csv.is_file(),
            "n_rgb_frames": n_rgb,
            "n_thermal_frames": n_t,
            "complete": ok,
        })
        if not ok:
            missing.append(name)

    complete = sum(1 for s in sessions if s["complete"])
    ready = complete > 0 and not missing
    return ready, {
        "sessions": sessions,
        "complete_sessions": complete,
        "total_sessions": len(sessions),
        "blocker": (
            f"{len(missing)} session(s) incomplete: "
            f"{', '.join(missing[:5])}{' ...' if len(missing) > 5 else ''}"
        ) if missing else None,
    }

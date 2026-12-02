"""PURE layout verifier.

Expected layout (provider structure):

    $RSBVP_PURE_ROOT/
        01-01/
            01-01/
                Image*.png   (frame images)
            01-01.json       (metadata + pulse rate)
        01-02/
            ...
        ...

10 subjects × 6 setups = 60 sequences of 1 minute each at 30 Hz.
Reference: finger clip pulse oximeter (CMS50E), 60 Hz.

Source: TU Ilmenau (gated, academic institutional email required)
Licence: access-controlled; not redistributable.
"""
from __future__ import annotations

import glob
import json
from pathlib import Path


def adapter(root: Path) -> tuple[bool, dict]:
    """Verify PURE layout: *-*/{*-*/, *-*.json} with frame images and metadata."""
    root = Path(root)
    if not root.is_dir():
        return False, {"blocker": f"{root} is not a directory"}

    session_dirs = sorted(glob.glob(str(root / "*-*")))
    if not session_dirs:
        return False, {
            "blocker": f"no *-* session directories under {root}",
            "top_level": [p.name for p in root.iterdir()][:20],
        }

    sessions = []
    missing = []
    for d in session_dirs:
        dpath = Path(d)
        name = dpath.name
        inner = dpath / name
        json_file = dpath / f"{name}.json"
        images = sorted(glob.glob(str(inner / "Image*.png")))
        ok = inner.is_dir() and json_file.is_file() and len(images) > 0
        meta = {}
        if json_file.is_file():
            try:
                with json_file.open(encoding="utf-8") as f:
                    meta = json.load(f)
            except (OSError, json.JSONDecodeError):
                meta = {"_json_error": True}
        sessions.append({
            "session": name,
            "path": dpath.name,
            "inner_dir": inner.is_dir(),
            "json": json_file.is_file(),
            "n_images": len(images),
            "complete": ok,
            "meta_keys": list(meta.keys())[:10],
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

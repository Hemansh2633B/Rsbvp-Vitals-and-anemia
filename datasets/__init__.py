"""Phase 6: dataset infrastructure for rPPG benchmarking.

This module registers the five target datasets (UBFC-rPPG, PURE, MMPD, SCAMPS,
iBVP) with their access requirements, licences, official sources, and loader
adapters. It does **not** download anything — downloading a restricted dataset
from an unofficial mirror would violate its licence. A dataset is "present" only
when its archive/tree exists under ``RSBVP_DATA_ROOT`` (or an override), and
"ready" only when a dataset-specific loader can verify its layout.

Loaders live in ``datasets/loaders/``. Each loader is deliberately small and
lives behind a common interface so dataset-specific quirks cannot leak into the
shared metrics/splits code.

Subject-independent splits with fixed seeds are in ``datasets/splits.py``.
Benchmark orchestration is in ``datasets/benchmark.py``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

#: Canonical dataset access/licence facts, written from each provider's own
#: statements. See docs/DATA_READINESS.md for fetch dates and exact wording.
DATASETS: dict[str, dict] = {
    "rppg10": {
        "label": "rPPG-10 (bundled, CC BY-NC-SA 4.0)",
        "access": "bundled",
        "licence": "CC BY-NC-SA 4.0 (non-commercial, share-alike, attribution).",
        "redistributable": True,
        "official_source": (
            "Mendeley Data, doi:10.17632/bx8982xgwt.1 "
            "(<https://data.mendeley.com/datasets/bx8982xgwt/1>)."
        ),
        "present": True,  # data/rPPG-10.zip is committed (documented exception)
        "blocker": "",
        "intake": (
            "Unpack data/rPPG-10.zip under $RSBVP_DATA_ROOT/rppg10/ (never commit "
            "the unpacked tree). See docs/RPPG10_VALIDATION.md."
        ),
    },
    "ubfc_rppg": {
        "label": "UBFC-rPPG",
        "access": "request_from_provider",
        "licence": "Research use; redistribution restricted. Obtain from the provider.",
        "redistributable": False,
        "official_source": (
            "https://sites.google.com/view/ybenezeth/ubfcrppg "
            "(Google Drive / OneDrive distribution)."
        ),
        "present": False,
        "blocker": (
            "Archive not present. Requires accepting the provider's terms and "
            "obtaining it from the official distribution (Google Drive/OneDrive). "
            "This sandbox can only reach github.com/pypi.org/registry.npmjs.org, "
            "so the Google Drive/OneDrive links cannot be fetched from here."
        ),
        "intake": (
            "Obtain the archive from the official distribution outside this "
            "repository, point RSBVP_UBFC_ROOT at it, then run the adapter."
        ),
    },
    "pure": {
        "label": "PURE",
        "access": "request_from_provider",
        "licence": "Access controlled by TU Ilmenau; academic institutional email required.",
        "redistributable": False,
        "official_source": (
            "https://www.tu-ilmenau.de/en/university/departments/department-of-computer-science-and-automation/"
            "profile/institutes-and-groups/institute-of-computer-and-systems-engineering/"
            "group-for-neuroinformatics-and-cognitive-robotics/"
            "data-sets-code/pulse-rate-detection-dataset-pure"
        ),
        "present": False,
        "blocker": (
            "Gated access: requests must come from an academic institutional "
            "email account. Not present, and not obtainable automatically."
        ),
        "intake": (
            "Request access from TU Ilmenau from an academic email, keep the "
            "archive outside the repository, point RSBVP_PURE_ROOT at it."
        ),
    },
    "mmpd": {
        "label": "MMPD",
        "access": "request_from_provider",
        "licence": "Research use; commercial usage banned; redistribution restricted.",
        "redistributable": False,
        "official_source": (
            "https://github.com/McJackTang/MMPD_rPPG_dataset "
            "(data via OneDrive / Baidu Netdisk after signed release agreement)."
        ),
        "present": False,
        "blocker": (
            "Requires a signed data release agreement sent by faculty email. "
            "Full dataset is 370 GB (mini 48 GB). Not present in this workspace."
        ),
        "intake": (
            "Complete the release agreement, obtain via OneDrive/Baidu Netdisk, "
            "keep outside the repository, point RSBVP_MMPD_ROOT at it."
        ),
    },
    "scamps": {
        "label": "SCAMPS",
        "access": "public",
        "licence": "Research Use of Data Agreement v1.0 (non-commercial research).",
        "redistributable": True,
        "official_source": (
            "https://github.com/danmcduff/scampsdataset "
            "(data on Azure blob storage: example ~1.2 GB, labels CSV 60 MB, "
            "full videos 600 GB)."
        ),
        "present": False,
        "blocker": (
            "Public but hosted on Azure blob storage, which this sandbox cannot "
            "reach (allowed hosts: github.com, pypi.org, registry.npmjs.org only). "
            "Download the CSV labels (60 MB) or example videos (~1.2 GB) manually "
            "from the Azure URLs in the SCAMPS README, then point RSBVP_SCAMPS_ROOT."
        ),
        "intake": (
            "Download scamps_labels_csv.zip or scamps_videos_example.tar.gz from "
            "the Azure links in https://github.com/danmcduff/scampsdataset, "
            "extract under $RSBVP_DATA_ROOT/scamps/, run the adapter."
        ),
    },
    "ibvp": {
        "label": "iBVP",
        "access": "request_from_provider",
        "licence": "Academic research only; signed EULA required from academic supervisor.",
        "redistributable": False,
        "official_source": (
            "https://github.com/PhysiologicAILab/iBVP-Dataset "
            "(~400 GB compressed, request via EULA)."
        ),
        "present": False,
        "blocker": (
            "Requires a signed EULA from an academic supervisor; ~400 GB compressed. "
            "Not present and not obtainable automatically."
        ),
        "intake": (
            "Submit signed EULA to the authors, receive download link, obtain outside "
            "this repository, point RSBVP_IBVP_ROOT at it."
        ),
    },
}


@dataclass
class DatasetStatus:
    key: str
    label: str
    access: str
    licence: str
    official_source: str
    present: bool
    ready: bool
    blocker: str
    intake: str
    root: str | None = None
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "key": self.key, "label": self.label, "access": self.access,
            "licence": self.licence, "official_source": self.official_source,
            "present": self.present, "ready": self.ready,
            "blocker": self.blocker or None,
            "intake": self.intake, "root": self.root, "details": self.details,
        }


#: An adapter receives a root directory and returns (ready, details_or_blocker).
Adapter = Callable[[Path], tuple[bool, dict]]

from datasets.loaders import ADAPTERS as _LOADER_ADAPTERS  # noqa: E402

ADAPTERS: dict[str, Adapter] = dict(_LOADER_ADAPTERS)

ROOT_ENV_VARS = {
    "rppg10": "RSBVP_RPPG10_ROOT",
    "ubfc_rppg": "RSBVP_UBFC_ROOT",
    "pure": "RSBVP_PURE_ROOT",
    "mmpd": "RSBVP_MMPD_ROOT",
    "scamps": "RSBVP_SCAMPS_ROOT",
    "ibvp": "RSBVP_IBVP_ROOT",
}


def audit(
    root_override: dict[str, Path] | None = None,
    environ: dict[str, str] | None = None,
) -> list[DatasetStatus]:
    """Audit every registered dataset without downloading anything.

    Returns a list of DatasetStatus. ``ready`` is True only when a root is
    present and its loader verifies the layout.
    """
    import os

    env = environ if environ is not None else dict(os.environ)
    overrides = root_override or {}
    statuses: list[DatasetStatus] = []
    for key, spec in DATASETS.items():
        root_text = overrides.get(key) or env.get(ROOT_ENV_VARS[key])
        root = Path(root_text) if root_text else None
        present = bool(root and root.exists())
        ready = False
        details: dict = {}
        blocker = spec["blocker"]
        if present and root is not None:
            try:
                adapter = ADAPTERS.get(key)
                if adapter is None:
                    ready, details = False, {
                        "blocker": f"no loader registered for {key}"
                    }
                else:
                    ready, details = adapter(root)
            except Exception as exc:  # noqa: BLE001
                ready, details = False, {"blocker": f"loader raised: {exc}"}
            if not ready:
                blocker = details.get("blocker", blocker)
        elif root is not None:
            blocker = f"{root} does not exist (from {ROOT_ENV_VARS[key]})"
        statuses.append(DatasetStatus(
            key=key, label=spec["label"], access=spec["access"],
            licence=spec["licence"], official_source=spec["official_source"],
            present=present, ready=ready,
            blocker="" if ready else blocker,
            intake=spec["intake"], root=str(root) if root else None,
            details=details))
    return statuses


def readiness_summary(statuses: list[DatasetStatus]) -> dict:
    ready = [s.key for s in statuses if s.ready]
    return {
        "datasets_registered": len(statuses),
        "datasets_ready": ready,
        "datasets_blocked": [s.key for s in statuses if not s.ready],
        "any_ready": bool(ready),
        "note": (
            "No dataset is auto-downloaded. Real-world validation requires a "
            "lawfully obtained dataset supplied by the operator."
        ),
    }

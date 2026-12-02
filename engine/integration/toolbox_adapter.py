"""RSBVP adapter to the UbiComp Lab rPPG-Toolbox (Phase 1 integration layer).

The toolbox (https://github.com/ubicomplab/rPPG-Toolbox, RAIL-1.1, pinned
commit ``b7500b848f84ad7f86e277b4612563b69f4f88f9``) is an *external*
research environment. Its source is never copied into this repository; this
module only invokes it (subprocess) or reuses its published math (in-process).

Two integration paths, never mixed in-process:

1. ``run_inprocess`` -- trace-domain classical methods (GREEN / ICA / CHROM /
   POS / PBV) executed in this process by delegating to
   ``research/backends/reference_methods.py``. These are trace-domain
   implementations from the published algorithms, parameterised to match the
   toolbox's documented settings where they differ (e.g. CHROM 0.7-2.5 Hz vs
   reference 0.7-3.5 Hz is documented per-call). Engine reported as
   ``rsbvp_reference`` / version ``1.0.0``.

   LGI and OMIT are video-domain methods; they are NOT approximated on trace
   input here. Call ``run_subprocess`` with video data if you need them.

   Why not call the upstream functions directly? Upstream ``POS_WANG`` /
   ``CHROME_DEHAAN`` / ``ICA_POH`` use ``np.mat``, which was removed in NumPy
   2.x (this environment runs NumPy 2.4.6). Calling them raises
   ``AttributeError`` at runtime. Rather than shim upstream, RSBVP uses its own
   trace-domain ports and records the engine provenance honestly per record.

2. ``run_subprocess`` -- the existing subprocess contract
   (``research/backends/rppg_toolbox.py``): generate YAML, run
   ``python main.py --config_file ...`` in a user-provided toolbox checkout,
   parse aggregate metrics, emit ``backend_output_type="aggregate"`` records.
   Engine reported as ``rppg_toolbox`` / version = pinned commit. Also used for
   neural ``only_test`` inference (DeepPhys / PhysNet / TS-CAN /
   EfficientPhys / PhysFormer) with checkpoints resolved via ``model_registry``.

No streaming/live API is claimed: the upstream project has none. RSBVP supplies
its own windowing and per-window record export.
"""
from __future__ import annotations

import os
from typing import Optional

from research.backends.base import (
    BackendInfo,
    BackendRunResult,
    BackendUnavailable,
    ResearchBackend,
    TraceBackend,
    UnsupportedAlgorithm,
)
from research.backends import reference_methods
from research.backends.reference import ReferenceBackend
from research.backends.schema import BenchmarkRecord

PINNED_COMMIT = "b7500b848f84ad7f86e277b4612563b69f4f88f9"
TOOLBOX_URL = "https://github.com/ubicomplab/rPPG-Toolbox"
TOOLBOX_LICENSE = "RAIL-1.1"
ADAPTER_VERSION = "1.0.0"

#: Classical algorithms available in-process (trace domain, reference_methods).
INPROCESS_CLASSICAL = ("GREEN", "ICA", "CHROM", "POS", "PBV")
#: Video-domain classical methods: only via toolbox subprocess, never traced.
VIDEO_DOMAIN_CLASSICAL = ("LGI", "OMIT")
#: Neural models: only via toolbox subprocess (only_test), checkpoints bundled.
NEURAL_MODELS = ("DeepPhys", "PhysNet", "TS-CAN", "EfficientPhys", "PhysFormer")

_ALL_CLASSICAL = INPROCESS_CLASSICAL + VIDEO_DOMAIN_CLASSICAL


class _ReferenceTraceBackend(ReferenceBackend):
    """Thin ReferenceBackend that reports itself through the toolbox adapter."""

    name = "rsbvp_reference"
    version = "1.0.0"

    def info(self) -> BackendInfo:
        return BackendInfo(
            name=self.name,
            version=self.version,
            backend_type="reference-inprocess",
            license_id="MIT",
            source="research/backends/reference_methods.py (this repository)",
            integration="import (read-only)",
            pinned_commit=None,
            notes="Trace-domain ports of GREEN/ICA/CHROM/POS/PBV; "
                  "toolbox-equivalent parameters documented per method.",
        )


class ToolboxAdapter:
    """Facade over the three toolbox integration paths.

    Use :meth:`run_inprocess` for live/windowed trace inference (classical
    methods). Use :meth:`run_subprocess` for dataset benchmarking and neural
    ``only_test`` through the external toolbox checkout.
    """

    def __init__(self, toolbox_path: Optional[str] = None,
                 toolbox_python: str = "python3") -> None:
        self.toolbox_path = toolbox_path or os.environ.get("RSBVP_RPPG_TOOLBOX_PATH")
        self.toolbox_python = toolbox_python
        self._reference = _ReferenceTraceBackend()

    # ------------------------------------------------------------------ info
    def info(self) -> BackendInfo:
        return BackendInfo(
            name="rsbvp_toolbox_adapter",
            version=ADAPTER_VERSION,
            backend_type="adapter",
            license_id="MIT",
            source="engine/integration/toolbox_adapter.py (this repository)",
            integration="adapter over rPPG-Toolbox " + PINNED_COMMIT,
            pinned_commit=PINNED_COMMIT,
            notes=("Adapts rPPG-Toolbox (external, RAIL-1.1) without copying it. "
                   "In-process classical path uses research/backends/reference_methods.py "
                   "(rsbvp_reference); subprocess path runs the external toolbox "
                   "(rppg_toolbox@b7500b8)."),
        )

    def available(self) -> tuple[bool, str]:
        """Adapter is usable if at least one path is usable."""
        ok, _ = self._reference.available()
        if ok:
            return True, ""
        return False, "rsbvp_reference backend unavailable"

    def supported_algorithms(self) -> list[str]:
        return sorted(set(_ALL_CLASSICAL) | set(NEURAL_MODELS))

    # ------------------------------------------------------- in-process path
    def run_inprocess(self, recording, algorithms=None, window_seconds=12.0,
                      step_seconds=6.0, passband_hz=(0.7, 3.5), rois=None,
                      session_id: Optional[str] = None,
                      config_id: Optional[str] = None) -> BackendRunResult:
        """Run trace-domain classical methods over windows of ``recording``.

        Delegates to :class:`research.backends.ReferenceBackend.run`, which
        already windows via ``iter_windows`` (drops short tails, never pads),
        regularizes segments, rejects non-finite/long-gap windows, computes
        spectral quality tokens, and emits one :class:`BenchmarkRecord` per
        window with ``estimated_hr_bpm=None`` on failure (never fabricated).

        LGI/OMIT are rejected: they require video frames, not trace input.
        """
        wanted = []
        for name in (algorithms or list(INPROCESS_CLASSICAL)):
            upper = str(name).upper()
            if upper in VIDEO_DOMAIN_CLASSICAL:
                raise UnsupportedAlgorithm(
                    f"{upper} is video-domain; use run_subprocess with video input "
                    "the toolbox has no trace/live streaming API.")
            if upper not in INPROCESS_CLASSICAL:
                raise UnsupportedAlgorithm(
                    f"in-process path does not implement {name!r}; "
                    f"supported: {', '.join(INPROCESS_CLASSICAL)}")
            wanted.append(upper)

        result = self._reference.run(
            recording, algorithms=wanted, window_seconds=window_seconds,
            step_seconds=step_seconds, passband_hz=passband_hz, rois=rois)

        # Annotate Phase 3 fields: session_id, config_id, engine provenance.
        annotated = [
            _replace(rec, session_id=session_id, config_id=config_id)
            for rec in result.records
        ]
        result.records = annotated
        return result

    # ------------------------------------------------------ subprocess path
    def run_subprocess(self, toolbox_backend: ResearchBackend,
                       recording, algorithms=None, window_seconds=12.0,
                       step_seconds=6.0, passband_hz=(0.7, 3.5), rois=None,
                       session_id: Optional[str] = None,
                       config_id: Optional[str] = None) -> BackendRunResult:
        """Run an external subprocess backend (toolbox or pyVHR) over ``recording``.

        ``toolbox_backend`` is an already-instantiated
        ``research.backends.rppg_toolbox.RppgToolboxBackend`` (or pyVHR).
        Delegates to its ``run``; annotates records with session/config ids and
        engine provenance (``rppg_toolbox`` / pinned commit).
        """
        if not isinstance(toolbox_backend, ResearchBackend):
            raise TypeError("toolbox_backend must be a ResearchBackend instance")
        usable, reason = toolbox_backend.available()
        if not usable:
            raise BackendUnavailable(
                f"external backend not usable: {reason}",
                instructions="Provide RSBVP_RPPG_TOOLBOX_PATH to a checked-out "
                             + TOOLBOX_URL + " and a compatible Python env.")

        result = toolbox_backend.run(
            recording, algorithms=algorithms, window_seconds=window_seconds,
            step_seconds=step_seconds, passband_hz=passband_hz, rois=rois)
        annotated = [
            _replace(
                rec,
                session_id=session_id,
                config_id=config_id,
                engine="rppg_toolbox",
                engine_version=PINNED_COMMIT,
            )
            for rec in result.records
        ]
        result.records = annotated
        return result

    # ------------------------------------------------------ neural (subprocess)
    def run_neural_only_test(self, toolbox_backend: ResearchBackend, model: str,
                             recording, session_id: Optional[str] = None,
                             config_id: Optional[str] = None) -> BackendRunResult:
        """Delegate neural ``only_test`` inference to the toolbox subprocess.

        Checkpoints resolved from ``RSBVP_MODEL_ROOT`` /
        ``final_model_release/`` by the caller via
        :mod:`engine.integration.model_registry`. No weights are downloaded here.
        """
        upper = str(model).strip()
        if upper not in NEURAL_MODELS:
            raise UnsupportedAlgorithm(
                f"unknown neural model {model!r}; supported: "
                f"{', '.join(NEURAL_MODELS)}")
        result = toolbox_backend.run(
            recording, algorithms=[upper], window_seconds=12.0, step_seconds=6.0,
            passband_hz=(0.7, 3.5))
        annotated = [
            _replace(
                rec,
                session_id=session_id,
                config_id=config_id,
                engine="rppg_toolbox",
                engine_version=PINNED_COMMIT,
                model_version=upper,
            )
            for rec in result.records
        ]
        result.records = annotated
        return result


def _replace(record: BenchmarkRecord, **changes) -> BenchmarkRecord:
    """Return a copy of ``record`` with ``changes`` applied."""
    from dataclasses import replace as _dataclass_replace
    return _dataclass_replace(record, **changes)


__all__ = [
    "ToolboxAdapter", "PINNED_COMMIT", "TOOLBOX_URL", "TOOLBOX_LICENSE",
    "ADAPTER_VERSION", "INPROCESS_CLASSICAL", "VIDEO_DOMAIN_CLASSICAL",
    "NEURAL_MODELS",
]

"""Unified inference interface (Phase 3).

Every supported processing method is exposed through one entry point,
:class:`InferenceService.infer`. Input is validated against the
:class:`research.backends.base.RecordingInput` contract; each window produces
one :class:`research.backends.schema.BenchmarkRecord` carrying the full Phase 3
schema (algorithm, engine, engine version, model version, session id, config id,
sampling frequency, window duration, signal-quality status, measurement
availability, rejection reasons, processing errors).

Missing values are preserved as ``None`` -- they are never coerced to zero, and
no measurement is fabricated when inference fails.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Optional

import resource

from research.backends.base import (
    BackendError,
    BackendUnavailable,
    ResearchBackend,
    UnsupportedAlgorithm,
    configuration_hash,
)
from research.backends.schema import BenchmarkRecord
from research.backends.reference import ReferenceBackend
from engine.integration.toolbox_adapter import (
    ToolboxAdapter, INPROCESS_CLASSICAL, PINNED_COMMIT,
)
from engine.integration.config_manager import (
    InferenceConfig, default_inference_config, ConfigManager,
)


@dataclass
class InferenceRequest:
    """A single inference request."""

    recording: object  # research.backends.base.RecordingInput
    algorithm: str = "POS"
    config: Optional[InferenceConfig] = None
    session_id: Optional[str] = None
    #: When true, route to the external toolbox subprocess (dataset benchmarking
    #: / neural only_test) instead of the in-process reference path.
    use_toolbox_subprocess: bool = False
    toolbox_backend: Optional[ResearchBackend] = None


@dataclass
class InferenceResponse:
    """Normalized response: one record per window plus run-level metadata."""

    records: list = field(default_factory=list)  # list[BenchmarkRecord]
    backend: Optional[object] = None  # BackendInfo
    latency_s: float = 0.0
    peak_rss_mb: float | None = None  # process peak resident set size, MiB
    windows_total: int = 0
    windows_with_measurement: int = 0
    windows_rejected: int = 0
    rejection_reasons: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)  # run-level error messages


def _peak_rss_mb() -> float | None:
    """Process peak resident set size in MiB (Unix only; None elsewhere)."""
    try:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        # ru_maxrss is in KiB on Linux, bytes on macOS.
        kib = usage.ru_maxrss
        return round(kib / 1024.0, 2) if kib > 1_000_000 else round(kib / 1024.0, 2)
    except (AttributeError, OSError):
        return None


class InferenceService:
    """Unified inference over all supported backends/algorithms.

    Concurrency is controlled by a fixed-capacity semaphore so inference
    requests do not pile up unboundedly (controlled concurrency, Phase 10).
    Memory is sampled per call (memory monitoring, Phase 10).
    """

    def __init__(self, toolbox_path: Optional[str] = None,
                 config_manager: Optional[ConfigManager] = None,
                 max_concurrent: int = 2) -> None:
        self.adapter = ToolboxAdapter(toolbox_path=toolbox_path)
        self.config_manager = config_manager or ConfigManager()
        self._reference = ReferenceBackend()
        self._semaphore = threading.Semaphore(max_concurrent)
        self._max_concurrent = max_concurrent

    # ---------------------------------------------------------------- entry
    def infer(self, request: InferenceRequest) -> InferenceResponse:
        """Run inference for ``request`` and return a normalized response.

        Errors at the run level (missing backend, unsupported algorithm) are
        recorded in ``response.errors`` and never become fabricated
        measurements. Per-window failures yield a record with
        ``estimated_hr_bpm=None`` and a rejection-reason token.
        """
        response = InferenceResponse()

        # --- resolve configuration ---
        if request.config is not None:
            config = request.config
        else:
            config = default_inference_config(
                algorithm=request.algorithm,
                engine="rppg_toolbox" if request.use_toolbox_subprocess else "rsbvp_reference",
                engine_version=self.adapter.info().pinned_commit
                if request.use_toolbox_subprocess else "1.0.0",
            )
        self.config_manager.build(**config.to_dict())
        config_id = config.config_id

        # --- select backend ---
        use_subprocess = request.use_toolbox_subprocess
        backend: ResearchBackend
        engine_label: str
        engine_version: str

        if use_subprocess:
            if request.toolbox_backend is None:
                response.errors.append(
                    "toolbox_subprocess requested but no toolbox_backend provided")
                return response
            backend = request.toolbox_backend
            engine_label = "rppg_toolbox"
            engine_version = ToolboxAdapter.PINNED_COMMIT
        else:
            backend = self._reference
            engine_label = "rsbvp_reference"
            engine_version = "1.0.0"

        usable, reason = backend.available()
        if not usable:
            response.errors.append(
                f"backend {backend.name} unavailable: {reason}")
            response.backend = backend.info()
            return response

        # --- validate algorithms ---
        try:
            wanted = [str(request.algorithm).upper()]
            supported = backend.supported_algorithms()
            blocked = [a for a in wanted if a not in {s.upper() for s in supported}]
            if blocked:
                response.errors.append(
                    f"algorithm(s) {blocked} not supported by {backend.name}; "
                    f"supported: {supported}")
                response.backend = backend.info()
                return response
        except UnsupportedAlgorithm as exc:
            response.errors.append(str(exc))
            response.backend = backend.info()
            return response

        # --- run (controlled concurrency + memory monitoring) ---
        import time
        started = time.perf_counter()
        rss_before = _peak_rss_mb()
        acquired = self._semaphore.acquire(timeout=30)
        if not acquired:
            response.errors.append("inference concurrency limit reached; try again later")
            response.backend = backend.info()
            response.latency_s = time.perf_counter() - started
            return response
        try:
            if use_subprocess:
                result = self.adapter.run_subprocess(
                    backend, request.recording, algorithms=wanted,
                    window_seconds=config.window_seconds,
                    step_seconds=config.step_seconds,
                    passband_hz=config.passband_hz,
                    rois=tuple(config.rois),
                    session_id=request.session_id,
                    config_id=config_id)
            else:
                result = self.adapter.run_inprocess(
                    request.recording, algorithms=wanted,
                    window_seconds=config.window_seconds,
                    step_seconds=config.step_seconds,
                    passband_hz=config.passband_hz,
                    rois=tuple(config.rois),
                    session_id=request.session_id,
                    config_id=config_id)
        except (BackendUnavailable, UnsupportedAlgorithm, BackendError) as exc:
            response.errors.append(str(exc))
            response.backend = backend.info()
            response.latency_s = time.perf_counter() - started
            return response
        except Exception as exc:  # noqa: BLE001 -- isolate run-level failure
            response.errors.append(f"unexpected inference error: {type(exc).__name__}: {exc}")
            response.backend = backend.info()
            response.latency_s = time.perf_counter() - started
            return response
        finally:
            self._semaphore.release()
        rss_after = _peak_rss_mb()
        response.peak_rss_mb = rss_after if rss_after is not None else rss_before

        response.records = list(result.records)
        response.backend = result.backend
        response.latency_s = result.latency_s.get(request.algorithm, time.perf_counter() - started)
        response.windows_total = len(response.records)
        response.windows_with_measurement = sum(
            1 for r in response.records if r.measurement_available)
        response.windows_rejected = sum(
            1 for r in response.records
            if r.signal_quality and r.signal_quality.split(":", 1)[0]
               in ("rejected", "unavailable"))
        # tally rejection-reason buckets
        reasons: dict[str, int] = {}
        for r in response.records:
            if r.signal_quality and r.signal_quality.split(":", 1)[0] in ("rejected", "unavailable", "low_quality"):
                bucket = r.signal_quality.split(":", 1)[1] if ":" in r.signal_quality else r.signal_quality
                reasons[bucket] = reasons.get(bucket, 0) + 1
        response.rejection_reasons = reasons
        response.errors = list(result.warnings)  # surface backend warnings as notes
        return response

    # ---------------------------------------------------------------- helpers
    def available_engines(self) -> dict:
        """Snapshot of every engine/backend and its availability."""
        entries = {}
        # in-process reference
        ok, reason = self._reference.available()
        entries["rsbvp_reference"] = {
            "available": ok, "reason": reason,
            "algorithms": self._reference.supported_algorithms(),
            "engine_version": "1.0.0",
        }
        # adapter (in-process + subprocess paths)
        ok, reason = self.adapter.available()
        entries["rsbvp_toolbox_adapter"] = {
            "available": ok, "reason": reason,
            "algorithms": self.adapter.supported_algorithms(),
            "engine_version": PINNED_COMMIT,
            "note": "in-process classical + subprocess toolbox/pyVHR/neural",
        }
        return entries

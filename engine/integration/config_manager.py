"""Experiment configuration management for the RSBVP inference service.

Provides :class:`ConfigManager`, which builds, hashes and versions the
configuration objects that drive every inference run. Every :class:`BenchmarkRecord`
carries a ``configuration_hash`` (and short ``config_id``) so results are fully
traceable to the exact algorithm, windowing, passband and quality settings that
produced them.

Nothing here touches the rPPG-Toolbox upstream; this is pure RSBVP configuration
bookkeeping.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from research.backends.base import configuration_hash


@dataclass(frozen=True)
class InferenceConfig:
    """Immutable configuration for one inference run.

    ``config_id`` is derived automatically from ``configuration_hash`` when not
    supplied, so two identical configs always share one id.
    """

    algorithm: str
    engine: str  # "rsbvp_reference", "rsbvp_native", "rppg_toolbox", "rppg_toolbox_subprocess"
    engine_version: str
    window_seconds: float
    step_seconds: float
    passband_hz: tuple[float, float]
    min_hz: float
    max_hz: float
    rois: tuple[str, ...]
    model: str | None = None
    model_checkpoint: str | None = None
    quality: dict[str, Any] = field(default_factory=dict)
    config_id: str | None = None
    configuration_hash: str | None = None

    def __post_init__(self):
        # Frozen dataclass: compute derived fields in __post_init__ via object.__setattr__.
        if self.configuration_hash is None:
            object.__setattr__(
                self,
                "configuration_hash",
                configuration_hash(self.to_dict(include_hash=False)),
            )
        if self.config_id is None:
            object.__setattr__(self, "config_id", self.configuration_hash[:16])

    def to_dict(self, include_hash: bool = True) -> dict:
        data = {
            "algorithm": self.algorithm,
            "engine": self.engine,
            "engine_version": self.engine_version,
            "window_seconds": self.window_seconds,
            "step_seconds": self.step_seconds,
            "passband_hz": [self.passband_hz[0], self.passband_hz[1]],
            "min_hz": self.min_hz,
            "max_hz": self.max_hz,
            "rois": list(self.rois),
            "model": self.model,
            "model_checkpoint": self.model_checkpoint,
            "quality": self.quality,
        }
        if include_hash and self.configuration_hash:
            data["configuration_hash"] = self.configuration_hash
        return data


class ConfigManager:
    """Builds and caches :class:`InferenceConfig` objects.

    Configs are content-addressed: identical inputs yield the same
    ``configuration_hash``/``config_id``. Store configs keyed by ``config_id``
    so the inference service and the results API can look a run up later.
    """

    def __init__(self) -> None:
        self._configs: dict[str, InferenceConfig] = {}

    def build(self, **kwargs) -> InferenceConfig:
        """Create (or return the cached) config for the given kwargs."""
        cfg = InferenceConfig(**kwargs)
        self._configs[cfg.config_id] = cfg
        return cfg

    def get(self, config_id: str) -> InferenceConfig | None:
        return self._configs.get(config_id)

    def all(self) -> list[InferenceConfig]:
        return list(self._configs.values())


def default_inference_config(algorithm: str = "POS",
                             engine: str = "rsbvp_reference",
                             engine_version: str = "1.0.0",
                             window_seconds: float = 12.0,
                             step_seconds: float = 6.0,
                             passband_hz: tuple[float, float] = (0.7, 3.5),
                             rois: tuple[str, ...] = ("forehead", "left_cheek", "right_cheek")) -> InferenceConfig:
    """Convenience: a research-default config (CHROM/POS/GREEN-style passband)."""
    return InferenceConfig(
        algorithm=algorithm,
        engine=engine,
        engine_version=engine_version,
        window_seconds=window_seconds,
        step_seconds=step_seconds,
        passband_hz=passband_hz,
        min_hz=passband_hz[0],
        max_hz=passband_hz[1],
        rois=rois,
    )

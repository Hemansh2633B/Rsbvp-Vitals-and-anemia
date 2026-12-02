"""Neural-model checkpoint provenance for the rPPG-Toolbox engine.

RSBVP never ships neural weights. Checkpoints live in the toolbox's
``final_model_release/`` (bundled with the submodule, ~298 MB) or under
``RSBVP_MODEL_ROOT``, and are resolved by name + sha256. Nothing is downloaded
automatically.

This module wraps ``research/backends/neural.py``'s ``checkpoint_status`` /
``MODEL_REGISTRY`` and adds a small registry of input contracts so callers can
tell, before invoking the toolbox, whether a model is available and what input
shape it expects.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from research.backends.neural import MODEL_REGISTRY, checkpoint_status  # type: ignore

#: Documented input contract per neural model (from the upstream toolbox, commit
#: b7500b8). ``frames`` is the per-chunk frame count; ``resize`` is the frame
#: spatial size; ``channels`` is the input channel count the model expects.
#: These describe the toolbox's published contract; they are not guarantees the
#: bundled checkpoint will produce meaningful output until tested.
MODEL_CONTRACTS = {
    "DeepPhys":   {"fps": 30, "resize": 72, "frames": 180,  "channels": 6,  "note": "DiffNormalized + Standardized, channel-concatenated (T,72,72,6)"},
    "PhysNet":    {"fps": 30, "resize": 72, "frames": 128,  "channels": 3,  "note": "3D-CNN over (N,3,T,72,72)"},
    "TS-CAN":     {"fps": 30, "resize": 72, "frames": 180,  "channels": 6,  "note": "DiffNormalized + Standardized (T,72,72,6)"},
    "EfficientPhys": {"fps": 30, "resize": 72, "frames": 160, "channels": 3, "note": "Standardized only; torch.diff applied internally"},
    "PhysFormer": {"fps": 30, "resize": 128, "frames": 128, "channels": 3,  "note": "Transformer; 128x128 input"},
}


@dataclass
class ModelEntry:
    """Provenance for one neural model checkpoint."""

    model: str
    available: bool
    detail: str
    path: Optional[str]
    contract: dict
    sha256: Optional[str] = None


class ModelRegistry:
    """Resolves neural-model checkpoints and reports availability."""

    def __init__(self, model_root: Optional[str] = None) -> None:
        self.model_root = model_root

    def status(self, model: str) -> ModelEntry:
        ok, detail, path = checkpoint_status(model)
        contract = MODEL_CONTRACTS.get(model, {})
        entry = ModelEntry(
            model=model,
            available=bool(ok),
            detail=detail,
            path=str(path) if path else None,
            contract=contract,
        )
        if path is not None:
            entry.sha256 = self._sha256(path)
        return entry

    def all_status(self) -> list[ModelEntry]:
        return [self.status(m) for m in sorted(MODEL_REGISTRY)]

    def supported_models(self) -> list[str]:
        return sorted(MODEL_REGISTRY)

    @staticmethod
    def _sha256(path) -> Optional[str]:
        import hashlib
        try:
            h = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            return h.hexdigest()
        except OSError:
            return None

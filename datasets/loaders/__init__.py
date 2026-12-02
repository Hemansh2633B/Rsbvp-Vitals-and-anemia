"""Phase 6: per-dataset layout verifiers (adapters).

Each adapter receives a root directory and returns ``(ready, details_or_blocker)``.
Adapters never download; they only verify that a locally obtained tree matches
the expected layout.
"""
from __future__ import annotations

from pathlib import Path

# Each loader module exposes a module-level ``adapter`` callable.
from .ubfc_rppg import adapter as ubfc_rppg_adapter  # noqa: F401
from .pure import adapter as pure_adapter  # noqa: F401
from .mmpd import adapter as mmpd_adapter  # noqa: F401
from .scamps import adapter as scamps_adapter  # noqa: F401
from .ibvp import adapter as ibvp_adapter  # noqa: F401

ADAPTERS: dict[str, object] = {
    "ubfc_rppg": ubfc_rppg_adapter,
    "pure": pure_adapter,
    "mmpd": mmpd_adapter,
    "scamps": scamps_adapter,
    "ibvp": ibvp_adapter,
}

__all__ = ["ADAPTERS"]

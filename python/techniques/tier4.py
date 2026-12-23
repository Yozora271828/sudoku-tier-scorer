"""Tier 4 (Dynamic Chains & ALS) detector stubs — implemented in Phase 3."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from board import Board
from defs import Step

Tier4Detector = Callable[[Board, Any], Step | None]


def build_aux_views(board: Board) -> None:
    """Lazy builder for strong/weak link graph and ALS list (Phase 3)."""
    return None


TIER4_DETECTORS: tuple[Tier4Detector, ...] = ()

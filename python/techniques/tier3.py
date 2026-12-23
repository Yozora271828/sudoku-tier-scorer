"""Tier 3 (Fixed Cross-Unit Patterns) detector stubs — implemented in Phase 2."""

from __future__ import annotations

from collections.abc import Callable

from board import Board
from defs import Step

Detector = Callable[[Board], Step | None]

TIER3_DETECTORS: tuple[Detector, ...] = ()

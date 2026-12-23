"""Tier 1 (Fast Path) detectors: Full House, Naked Single, Hidden Single."""

from __future__ import annotations

from collections.abc import Callable

from board import Board
from defs import ScorerConfig, Step, Tech
from tables import BIT, LSB_DIGIT, N, POPCOUNT, UNIT_NAMES, UNITS, cell_name

Detector = Callable[[Board], Step | None]


def find_full_house(board: Board) -> Step | None:
    """Find the first unit (0..26) with exactly one empty cell."""
    values = board.values
    cands = board.cands
    for u in range(27):
        empty_cell = -1
        empty_count = 0
        for c in UNITS[u]:
            if values[c] == 0:
                empty_cell = c
                empty_count += 1
                if empty_count > 1:
                    break
        if empty_count == 1:
            mask = cands[empty_cell]
            if POPCOUNT[mask] == 1:
                d = LSB_DIGIT[mask]
                return Step(
                    tech=Tech.FULL_HOUSE,
                    tier=1,
                    placements=((empty_cell, d),),
                    detail=f"Full House {UNIT_NAMES[u]}: {cell_name(empty_cell)}={d}",
                )
    return None


def find_naked_single(board: Board) -> Step | None:
    """Find the first empty cell (0..80) with exactly one candidate."""
    values = board.values
    cands = board.cands
    for c in range(N):
        if values[c] == 0:
            mask = cands[c]
            if POPCOUNT[mask] == 1:
                d = LSB_DIGIT[mask]
                return Step(
                    tech=Tech.NAKED_SINGLE,
                    tier=1,
                    placements=((c, d),),
                    detail=f"Naked Single: {cell_name(c)}={d}",
                )
    return None


def find_hidden_single(board: Board) -> Step | None:
    """Find the first hidden single scanning unit-major (unit 0..26 -> digit 1..9)."""
    values = board.values
    cands = board.cands
    for u in range(27):
        unit = UNITS[u]
        placed_mask = 0
        for c in unit:
            v = values[c]
            if v != 0:
                placed_mask |= BIT[v]
        for d in range(1, 10):
            bit = BIT[d]
            if placed_mask & bit:
                continue
            target = -1
            cnt = 0
            for c in unit:
                if values[c] == 0 and (cands[c] & bit):
                    target = c
                    cnt += 1
                    if cnt > 1:
                        break
            if cnt == 1:
                return Step(
                    tech=Tech.HIDDEN_SINGLE,
                    tier=1,
                    placements=((target, d),),
                    detail=f"Hidden Single {UNIT_NAMES[u]}: {cell_name(target)}={d}",
                )
    return None


def tier1_detectors(config: ScorerConfig) -> tuple[Detector, ...]:
    """Return canonical Tier 1 detector sequence for the given config."""
    if config.hidden_single_first:
        return (find_full_house, find_hidden_single, find_naked_single)
    return (find_full_house, find_naked_single, find_hidden_single)

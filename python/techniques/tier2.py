"""Tier 2 (Single-Unit Eliminations) detectors.

Canonical scan order (Design.md §4):
  1. Pointing Pair / Triple
  2. Box / Line Reduction
  3. Naked Pair  (single-unit elimination scope)
  4. Hidden Pair
  5. Naked Triple (single-unit elimination scope)
  6. Hidden Triple
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from itertools import combinations

from board import Board
from defs import Step, Tech
from tables import (
    ALL,
    BIT,
    BOX,
    BOXES,
    COL,
    COLS,
    DIGITS_OF,
    POPCOUNT,
    ROW,
    ROWS,
    UNIT_NAMES,
    UNITS,
    cell_name,
)

Detector = Callable[[Board], Step | None]


def find_pointing(board: Board) -> Step | None:
    """Box 0..8 -> digit 1..9 -> row-confined, then col-confined."""
    values = board.values
    cands = board.cands
    for b in range(9):
        box_cells = BOXES[b]
        for d in range(1, 10):
            bit = BIT[d]
            pos = [c for c in box_cells if values[c] == 0 and (cands[c] & bit)]
            if len(pos) < 2:
                continue

            # Row-confined check
            r0 = ROW[pos[0]]
            if all(ROW[c] == r0 for c in pos):
                elims = tuple(
                    (c, d)
                    for c in ROWS[r0]
                    if BOX[c] != b and values[c] == 0 and (cands[c] & bit)
                )
                if elims:
                    kind = "Pair" if len(pos) == 2 else "Triple"
                    return Step(
                        tech=Tech.POINTING_PAIR_TRIPLE,
                        tier=2,
                        eliminations=elims,
                        detail=(
                            f"Pointing {kind} d={d} in b{b + 1}->{UNIT_NAMES[r0]} "
                            f"({','.join(cell_name(c) for c in pos)})"
                        ),
                    )

            # Col-confined check
            c0 = COL[pos[0]]
            if all(COL[c] == c0 for c in pos):
                elims = tuple(
                    (c, d)
                    for c in COLS[c0]
                    if BOX[c] != b and values[c] == 0 and (cands[c] & bit)
                )
                if elims:
                    kind = "Pair" if len(pos) == 2 else "Triple"
                    return Step(
                        tech=Tech.POINTING_PAIR_TRIPLE,
                        tier=2,
                        eliminations=elims,
                        detail=(
                            f"Pointing {kind} d={d} in b{b + 1}->{UNIT_NAMES[9 + c0]} "
                            f"({','.join(cell_name(c) for c in pos)})"
                        ),
                    )
    return None


def find_box_line(board: Board) -> Step | None:
    """Line unit 0..17 -> digit 1..9 -> confined to single box -> eliminate from rest of box."""
    values = board.values
    cands = board.cands
    for u in range(18):
        unit = UNITS[u]
        for d in range(1, 10):
            bit = BIT[d]
            pos = [c for c in unit if values[c] == 0 and (cands[c] & bit)]
            if len(pos) < 2:
                continue
            b0 = BOX[pos[0]]
            if all(BOX[c] == b0 for c in pos):
                if u < 9:
                    elims = tuple(
                        (c, d)
                        for c in BOXES[b0]
                        if ROW[c] != u and values[c] == 0 and (cands[c] & bit)
                    )
                else:
                    col_idx = u - 9
                    elims = tuple(
                        (c, d)
                        for c in BOXES[b0]
                        if COL[c] != col_idx and values[c] == 0 and (cands[c] & bit)
                    )
                if elims:
                    return Step(
                        tech=Tech.BOX_LINE_REDUCTION,
                        tier=2,
                        eliminations=elims,
                        detail=(
                            f"Box/Line Reduction d={d} in {UNIT_NAMES[u]}->b{b0 + 1} "
                            f"({','.join(cell_name(c) for c in pos)})"
                        ),
                    )
    return None


def find_naked_subset(board: Board, k: int) -> Step | None:
    """Find a Naked Subset of size k (2, 3, or 4) eliminating ONLY within the scanned unit."""
    if k == 2:
        tech, tier, label = Tech.NAKED_PAIR, 2, "Pair"
    elif k == 3:
        tech, tier, label = Tech.NAKED_TRIPLE, 2, "Triple"
    elif k == 4:
        tech, tier, label = Tech.NAKED_QUAD, 3, "Quad"
    else:
        raise ValueError(f"Unsupported naked subset size k={k}")

    values = board.values
    cands = board.cands
    for u in range(27):
        empty_cells = [c for c in UNITS[u] if values[c] == 0]
        if len(empty_cells) <= k:
            continue
        eligible = [c for c in empty_cells if 2 <= POPCOUNT[cands[c]] <= k]
        if len(eligible) < k:
            continue

        for comb in combinations(eligible, k):
            union_mask = 0
            for c in comb:
                union_mask |= cands[c]
            if POPCOUNT[union_mask] != k:
                continue

            comb_set = set(comb)
            elims: list[tuple[int, int]] = []
            for other in empty_cells:
                if other in comb_set:
                    continue
                overlap = cands[other] & union_mask
                if overlap:
                    for d in DIGITS_OF[overlap]:
                        elims.append((other, d))
            if elims:
                digits_str = ",".join(str(d) for d in DIGITS_OF[union_mask])
                cells_str = ",".join(cell_name(c) for c in comb)
                return Step(
                    tech=tech,
                    tier=tier,
                    eliminations=tuple(elims),
                    detail=f"Naked {label} {{{digits_str}}} in {UNIT_NAMES[u]} ({cells_str})",
                )
    return None


def find_hidden_subset(board: Board, k: int) -> Step | None:
    """Find a Hidden Subset of size k (2, 3, or 4) stripping extra candidates."""
    if k == 2:
        tech, tier, label = Tech.HIDDEN_PAIR, 2, "Pair"
    elif k == 3:
        tech, tier, label = Tech.HIDDEN_TRIPLE, 2, "Triple"
    elif k == 4:
        tech, tier, label = Tech.HIDDEN_QUAD, 3, "Quad"
    else:
        raise ValueError(f"Unsupported hidden subset size k={k}")

    values = board.values
    cands = board.cands
    for u in range(27):
        unit = UNITS[u]
        pos_by_digit: dict[int, list[int]] = {}
        eligible_digits: list[int] = []
        for d in range(1, 10):
            bit = BIT[d]
            cells = [c for c in unit if values[c] == 0 and (cands[c] & bit)]
            if 2 <= len(cells) <= k:
                pos_by_digit[d] = cells
                eligible_digits.append(d)
        if len(eligible_digits) < k:
            continue

        for dcomb in combinations(eligible_digits, k):
            cell_union: set[int] = set()
            keep_mask = 0
            for d in dcomb:
                cell_union.update(pos_by_digit[d])
                keep_mask |= BIT[d]
            if len(cell_union) != k:
                continue

            strip_mask = ALL ^ keep_mask
            ordered_cells = sorted(cell_union)
            elims: list[tuple[int, int]] = []
            for c in ordered_cells:
                extra = cands[c] & strip_mask
                if extra:
                    for ed in DIGITS_OF[extra]:
                        elims.append((c, ed))
            if elims:
                digits_str = ",".join(str(d) for d in dcomb)
                cells_str = ",".join(cell_name(c) for c in ordered_cells)
                return Step(
                    tech=tech,
                    tier=tier,
                    eliminations=tuple(elims),
                    detail=f"Hidden {label} {{{digits_str}}} in {UNIT_NAMES[u]} ({cells_str})",
                )
    return None


TIER2_DETECTORS: tuple[Detector, ...] = (
    find_pointing,
    find_box_line,
    partial(find_naked_subset, k=2),
    partial(find_hidden_subset, k=2),
    partial(find_naked_subset, k=3),
    partial(find_hidden_subset, k=3),
)

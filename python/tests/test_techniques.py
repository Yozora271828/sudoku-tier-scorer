"""Unit tests for Tier 1 and Tier 2 detectors (positive, negative, tie-break, single-unit scope)."""

from board import Board
from defs import Tech
from tables import ALL, BIT, BOXES, COLS, ROWS
from techniques.tier1 import find_full_house, find_hidden_single, find_naked_single
from techniques.tier2 import (
    find_box_line,
    find_hidden_subset,
    find_naked_subset,
    find_pointing,
)


def _mask(*digits: int) -> int:
    m = 0
    for d in digits:
        m |= BIT[d]
    return m


def _blank_board(default_cand: int = ALL) -> tuple[list[int], list[int]]:
    return [0] * 81, [default_cand] * 81


# ---- Tier 1 ----


def test_full_house_positive_negative_and_tiebreak() -> None:
    vals, cands = _blank_board()
    # Negative: no unit with 1 empty cell
    assert find_full_house(Board.from_candidates(vals, cands)) is None

    # Fill row 1 (u=1) except r2c9 (cell 17) AND row 0 (u=0) except r1c9 (cell 8)
    for c in range(8):
        vals[c] = c + 1
        cands[c] = BIT[c + 1]
    cands[8] = BIT[9]
    for c in range(8):
        vals[9 + c] = c + 1
        cands[9 + c] = BIT[c + 1]
    cands[17] = BIT[9]

    step = find_full_house(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.FULL_HOUSE
    assert step.tier == 1
    # Canonical unit order: row 0 (u=0) beats row 1 (u=1)
    assert step.placements == ((8, 9),)


def test_naked_single_positive_negative_and_tiebreak() -> None:
    vals, cands = _blank_board(_mask(1, 2))
    assert find_naked_single(Board.from_candidates(vals, cands)) is None

    cands[25] = BIT[7]
    cands[10] = BIT[4]
    step = find_naked_single(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.NAKED_SINGLE
    # Canonical cell order: cell 10 beats cell 25
    assert step.placements == ((10, 4),)


def test_hidden_single_unit_major_tiebreak() -> None:
    vals, cands = _blank_board(_mask(1, 2, 3))
    assert find_hidden_single(Board.from_candidates(vals, cands)) is None

    # Digit 5 only in r1c4 (cell 3) in row 0; digit 4 only in r1c8 (cell 7) in row 0
    cands[3] |= BIT[5]
    cands[7] |= BIT[4]
    # Also digit 9 only in r2c1 (cell 9) in row 1
    cands[9] |= BIT[9]

    step = find_hidden_single(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.HIDDEN_SINGLE
    # Unit 0 before unit 1; within unit 0, digit 4 before digit 5
    assert step.placements == ((7, 4),)


# ---- Tier 2 ----


def test_pointing_row_col_negative_and_order() -> None:
    # Set up box 0 where digit 7 is confined to row 0 (cells 0, 1) and appears at r1c5 (cell 4)
    vals, cands = _blank_board(_mask(1, 2, 3))
    cands[0] |= BIT[7]
    cands[1] |= BIT[7]
    # Negative: no external cell in row 0 has 7 -> returns None
    assert find_pointing(Board.from_candidates(vals, cands)) is None

    cands[4] |= BIT[7]
    cands[8] |= BIT[7]
    step = find_pointing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.POINTING_PAIR_TRIPLE
    assert step.eliminations == ((4, 7), (8, 7))

    # Col-confined pointing in box 0 (digit 6 in cells 0, 9 -> eliminates from cell 27)
    vals2, cands2 = _blank_board(_mask(1, 2, 3))
    cands2[0] |= BIT[6]
    cands2[9] |= BIT[6]
    cands2[27] |= BIT[6]
    step2 = find_pointing(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.eliminations == ((27, 6),)


def test_box_line_reduction_positive_and_negative() -> None:
    vals, cands = _blank_board(_mask(1, 2, 3))
    # Digit 8 in row 0 confined to box 0 (cells 0, 2)
    cands[0] |= BIT[8]
    cands[2] |= BIT[8]
    # Negative: no other cell in box 0 has 8
    assert find_box_line(Board.from_candidates(vals, cands)) is None

    # Add 8 to r2c2 (cell 10) and r3c1 (cell 18) inside box 0
    cands[10] |= BIT[8]
    cands[18] |= BIT[8]
    step = find_box_line(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.BOX_LINE_REDUCTION
    assert step.eliminations == ((10, 8), (18, 8))


def test_naked_pair_single_unit_scope_for_locked_pair() -> None:
    """Verify Q2 decision: a locked Naked Pair (sharing row 0 and box 0) eliminates
    ONLY from the unit currently being scanned (row 0), NOT from box 0 in the same step.
    """
    vals, cands = _blank_board(_mask(4, 5, 6))
    # Locked pair {1, 2} at r1c1 (cell 0) and r1c2 (cell 1) — both in row 0 AND box 0
    cands[0] = _mask(1, 2)
    cands[1] = _mask(1, 2)
    # Candidate 1 present in row 0 outside box 0 (r1c5 = cell 4)
    cands[4] = _mask(1, 4, 5)
    # Candidate 2 present in box 0 outside row 0 (r2c1 = cell 9)
    cands[9] = _mask(2, 4, 5)

    b = Board.from_candidates(vals, cands)
    step1 = find_naked_subset(b, k=2)
    assert step1 is not None
    assert step1.tech == Tech.NAKED_PAIR
    # Row 0 (u=0) is scanned before box 0 (u=18): ONLY cell 4 is eliminated!
    assert step1.eliminations == ((4, 1),)

    # Apply step1; on the next scan, box 0 (u=18) picks up cell 9 as a separate step
    b.eliminate(4, 1)
    step2 = find_naked_subset(b, k=2)
    assert step2 is not None
    assert step2.tech == Tech.NAKED_PAIR
    assert step2.eliminations == ((9, 2),)


def test_naked_pair_negative_noop() -> None:
    vals, cands = _blank_board(_mask(4, 5, 6))
    cands[0] = _mask(1, 2)
    cands[1] = _mask(1, 2)
    # No other cell in row 0 or box 0 has 1 or 2 -> must return None
    assert find_naked_subset(Board.from_candidates(vals, cands), k=2) is None


def test_hidden_pair_positive_and_negative() -> None:
    vals, cands = _blank_board(_mask(1, 2, 3, 4))
    # Confine digits 8 and 9 in row 0 to cells 0 and 5
    cands[0] = _mask(8, 9)
    cands[5] = _mask(8, 9)
    # Negative: no extra candidates to strip
    assert find_hidden_subset(Board.from_candidates(vals, cands), k=2) is None

    # Add extra candidates 1, 2 to cell 0 and 3 to cell 5
    cands[0] = _mask(1, 2, 8, 9)
    cands[5] = _mask(3, 8, 9)
    step = find_hidden_subset(Board.from_candidates(vals, cands), k=2)
    assert step is not None
    assert step.tech == Tech.HIDDEN_PAIR
    assert step.eliminations == ((0, 1), (0, 2), (5, 3))


def test_naked_triple_positive_and_negative() -> None:
    vals, cands = _blank_board(_mask(5, 6, 7, 8))
    # Classic incomplete naked triple {1,2}, {2,3}, {1,3} in col 0 (cells 0, 9, 27)
    cands[0] = _mask(1, 2)
    cands[9] = _mask(2, 3)
    cands[27] = _mask(1, 3)
    assert find_naked_subset(Board.from_candidates(vals, cands), k=3) is None

    # Add target candidates 1, 3 to r5c1 (cell 36) in col 0
    cands[36] = _mask(1, 3, 5, 6)
    step = find_naked_subset(Board.from_candidates(vals, cands), k=3)
    assert step is not None
    assert step.tech == Tech.NAKED_TRIPLE
    assert step.eliminations == ((36, 1), (36, 3))


def test_hidden_triple_positive_and_negative() -> None:
    vals, cands = _blank_board(_mask(1, 2, 3, 4))
    # Digits 7, 8, 9 confined to 3 cells in box 4 (cells 30, 31, 40)
    cands[30] = _mask(7, 8)
    cands[31] = _mask(8, 9)
    cands[40] = _mask(7, 9)
    assert find_hidden_subset(Board.from_candidates(vals, cands), k=3) is None

    # Add extra candidate 2 to cell 30 and 4 to cell 40
    cands[30] |= BIT[2]
    cands[40] |= BIT[4]
    step = find_hidden_subset(Board.from_candidates(vals, cands), k=3)
    assert step is not None
    assert step.tech == Tech.HIDDEN_TRIPLE
    assert step.eliminations == ((30, 2), (40, 4))

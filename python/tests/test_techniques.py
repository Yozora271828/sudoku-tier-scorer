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
from techniques.tier3 import (
    find_empty_rectangle,
    find_hidden_quad,
    find_naked_quad,
    find_skyscraper,
    find_swordfish,
    find_two_string_kite,
    find_unique_rectangle,
    find_w_wing,
    find_x_wing,
    find_xy_wing,
    find_xyz_wing,
)
from techniques.tier4 import (
    build_aux_views,
    find_aic,
    find_als_xz,
    find_x_chain,
    find_xy_chain,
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


# ---- Tier 3 ----


def _rc(r: int, c: int) -> int:
    """0-indexed (row, col) -> cell index."""
    return r * 9 + c


def test_x_wing_row_col_and_negative() -> None:
    # Row-based X-Wing on d=5 in rows 1, 4 cols 2, 6
    vals, cands = _blank_board(_mask(1, 2))
    for r in (1, 4):
        for c in (2, 6):
            cands[_rc(r, c)] |= BIT[5]
    # Negative: no elimination target in cover cols
    assert find_x_wing(Board.from_candidates(vals, cands)) is None

    cands[_rc(0, 2)] |= BIT[5]
    cands[_rc(7, 6)] |= BIT[5]
    step = find_x_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.X_WING
    assert step.tier == 3
    assert step.eliminations == ((_rc(0, 2), 5), (_rc(7, 6), 5))

    # Col-based X-Wing on d=4 in cols 0, 5 rows 2, 8 (add extra col in row 2 so row-based doesn't fire)
    vals2, cands2 = _blank_board(_mask(1, 2))
    for c in (0, 5):
        for r in (2, 8):
            cands2[_rc(r, c)] |= BIT[4]
    cands2[_rc(2, 3)] |= BIT[4]
    cands2[_rc(8, 7)] |= BIT[4]
    step2 = find_x_wing(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.X_WING
    assert step2.eliminations == ((_rc(2, 3), 4), (_rc(8, 7), 4))


def test_swordfish_row_col_and_negative() -> None:
    # Row-based incomplete 2-2-3 Swordfish on d=6 in rows (0, 3, 6) cols (1, 4, 7)
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 1)] |= BIT[6]
    cands[_rc(0, 4)] |= BIT[6]
    cands[_rc(3, 4)] |= BIT[6]
    cands[_rc(3, 7)] |= BIT[6]
    cands[_rc(6, 1)] |= BIT[6]
    cands[_rc(6, 4)] |= BIT[6]
    cands[_rc(6, 7)] |= BIT[6]
    assert find_swordfish(Board.from_candidates(vals, cands)) is None

    cands[_rc(2, 1)] |= BIT[6]
    cands[_rc(8, 7)] |= BIT[6]
    step = find_swordfish(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.SWORDFISH
    assert step.tier == 3
    assert step.eliminations == ((_rc(2, 1), 6), (_rc(8, 7), 6))

    # Col-based Swordfish on d=3 (break row-based eligibility with extra target in row 1)
    vals2, cands2 = _blank_board(_mask(1, 2))
    cands2[_rc(1, 0)] |= BIT[3]
    cands2[_rc(4, 0)] |= BIT[3]
    cands2[_rc(4, 3)] |= BIT[3]
    cands2[_rc(7, 3)] |= BIT[3]
    cands2[_rc(1, 6)] |= BIT[3]
    cands2[_rc(7, 6)] |= BIT[3]
    # Add 2 targets in row 1 outside cols 0,3,6 so row 1 has 4 candidates (ineligible as row base)
    cands2[_rc(1, 2)] |= BIT[3]
    cands2[_rc(1, 8)] |= BIT[3]
    step2 = find_swordfish(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.SWORDFISH
    assert step2.eliminations == ((_rc(1, 2), 3), (_rc(1, 8), 3))


def test_skyscraper_row_col_and_skips_x_wing() -> None:
    # Aligned X-Wing must NOT be reported as Skyscraper
    vals_x, cands_x = _blank_board(_mask(1, 2))
    for r in (0, 3):
        for c in (0, 4):
            cands_x[_rc(r, c)] |= BIT[7]
    cands_x[_rc(6, 0)] |= BIT[7]
    assert find_skyscraper(Board.from_candidates(vals_x, cands_x)) is None

    # Row-based Skyscraper on d=7: row 0 (c0, c4) and row 3 (c0, c5), base c0, roofs r1c5 & r4c6
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 0)] |= BIT[7]
    cands[_rc(0, 4)] |= BIT[7]
    cands[_rc(3, 0)] |= BIT[7]
    cands[_rc(3, 5)] |= BIT[7]
    # Negative: no peer of both roofs has 7
    assert find_skyscraper(Board.from_candidates(vals, cands)) is None

    # Target r1c6 (cell 5) sees r1c5 (same row) and r4c6 (same col)
    cands[_rc(0, 5)] |= BIT[7]
    # WAIT: adding r1c6 gives row 0 three 7s! Use r2c6 (box 1 -> sees r1c5 by box & r4c6 by col)
    cands[_rc(0, 5)] &= ALL ^ BIT[7]
    cands[_rc(1, 5)] |= BIT[7]
    # Wait: r2c6 sees r1c5 (box 1) and r4c6 (col 5). Row 1 has only 1 seven, fine!
    step = find_skyscraper(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.SKYSCRAPER
    assert step.tier == 3
    assert step.eliminations == ((_rc(1, 5), 7),)

    # Col-based Skyscraper on d=8: col 0 (r0, r4) and col 3 (r0, r5), base r0, roofs r5c1 & r6c4
    vals2, cands2 = _blank_board(_mask(1, 2))
    cands2[_rc(0, 0)] |= BIT[8]
    cands2[_rc(4, 0)] |= BIT[8]
    cands2[_rc(0, 3)] |= BIT[8]
    cands2[_rc(5, 3)] |= BIT[8]
    # Add a third 8 in row 5 (outside box 3) so row-based skyscraper doesn't fire first
    cands2[_rc(5, 1)] |= BIT[8]
    cands2[_rc(5, 8)] |= BIT[8]
    step2 = find_skyscraper(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.SKYSCRAPER
    assert step2.eliminations == ((_rc(5, 1), 8),)


def test_two_string_kite_positive_skips_shared_cell_and_negative() -> None:
    # Shared cell L-shape must be skipped
    vals_l, cands_l = _blank_board(_mask(1, 2))
    cands_l[_rc(0, 0)] |= BIT[3]
    cands_l[_rc(0, 5)] |= BIT[3]
    cands_l[_rc(4, 0)] |= BIT[3]
    cands_l[_rc(4, 5)] |= BIT[3]
    assert find_two_string_kite(Board.from_candidates(vals_l, cands_l)) is None

    # Valid Kite on d=3: row 0 (r1c1, r1c6), col 1 (r2c2, r6c2), meet in box 0
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 0)] |= BIT[3]
    cands[_rc(0, 5)] |= BIT[3]
    cands[_rc(1, 1)] |= BIT[3]
    cands[_rc(5, 1)] |= BIT[3]
    assert find_two_string_kite(Board.from_candidates(vals, cands)) is None

    # Target r6c6 (cell 50) sees r1c6 (col 5) and r6c2 (row 5)
    cands[_rc(5, 5)] |= BIT[3]
    step = find_two_string_kite(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.TWO_STRING_KITE
    assert step.tier == 3
    assert step.eliminations == ((_rc(5, 5), 3),)


def test_empty_rectangle_row_col_rejects_box_target_and_pointing() -> None:
    # 1. Single-line pointing in box 0 must NOT trigger ER
    vals_p, cands_p = _blank_board(_mask(1, 2))
    cands_p[_rc(0, 0)] |= BIT[9]
    cands_p[_rc(0, 2)] |= BIT[9]
    cands_p[_rc(4, 0)] |= BIT[9]
    cands_p[_rc(4, 7)] |= BIT[9]
    cands_p[_rc(0, 7)] |= BIT[9]
    assert find_empty_rectangle(Board.from_candidates(vals_p, cands_p)) is None

    # 2. Genuine ER in box 0 at (r0, c0): cells r0c1, r1c0, r2c0 + row 4 conj pair (r4c0, r4c7)
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 1)] |= BIT[9]
    cands[_rc(1, 0)] |= BIT[9]
    cands[_rc(2, 0)] |= BIT[9]
    cands[_rc(4, 0)] |= BIT[9]
    cands[_rc(4, 7)] |= BIT[9]
    assert find_empty_rectangle(Board.from_candidates(vals, cands)) is None

    # Target r0c7 (outside box 0)
    cands[_rc(0, 7)] |= BIT[9]
    step = find_empty_rectangle(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.EMPTY_RECTANGLE
    assert step.tier == 3
    assert step.eliminations == ((_rc(0, 7), 9),)

    # 3. Reject target INSIDE ER box (e.g. conj pair end at col 2 in same stack -> target r0c2 in box 0)
    vals_in, cands_in = _blank_board(_mask(1, 2))
    cands_in[_rc(0, 1)] |= BIT[9]
    cands_in[_rc(0, 2)] |= BIT[9]
    cands_in[_rc(1, 0)] |= BIT[9]
    cands_in[_rc(4, 0)] |= BIT[9]
    cands_in[_rc(4, 2)] |= BIT[9]
    assert find_empty_rectangle(Board.from_candidates(vals_in, cands_in)) is None

    # 4. Col conjugate pair variant: ER in box 0 at (r0, c0) + col 5 conj pair (r0c5, r6c5) -> elim r6c0
    vals_c, cands_c = _blank_board(_mask(1, 2))
    cands_c[_rc(0, 1)] |= BIT[4]
    cands_c[_rc(1, 0)] |= BIT[4]
    cands_c[_rc(0, 5)] |= BIT[4]
    cands_c[_rc(6, 5)] |= BIT[4]
    cands_c[_rc(6, 0)] |= BIT[4]
    # Break row 6 conjugate pair so col conjugate pair is tested unambiguously
    cands_c[_rc(6, 8)] |= BIT[4]
    step_c = find_empty_rectangle(Board.from_candidates(vals_c, cands_c))
    assert step_c is not None
    assert step_c.tech == Tech.EMPTY_RECTANGLE
    assert step_c.eliminations == ((_rc(6, 0), 4),)


def test_xy_wing_positive_negative_and_tiebreak() -> None:
    vals, cands = _blank_board(_mask(4, 5, 6))
    # Pivot r1c1 {1,2}, wing1 r1c5 {1,3}, wing2 r4c1 {2,3}
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(0, 4)] = _mask(1, 3)
    cands[_rc(3, 0)] = _mask(2, 3)
    assert find_xy_wing(Board.from_candidates(vals, cands)) is None

    # Target r4c5 sees wing1 (col 4) and wing2 (row 3)
    cands[_rc(3, 4)] = _mask(3, 4, 5)
    step = find_xy_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.XY_WING
    assert step.tier == 3
    assert step.eliminations == ((_rc(3, 4), 3),)


def test_w_wing_positive_rejects_overlap_and_negative() -> None:
    # Identical non-peering bivalue cells {1, 2} at r1c1 (0,0) and r5c5 (4,4)
    vals, cands = _blank_board(_mask(4, 5, 6))
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(4, 4)] = _mask(1, 2)
    # Strong link on digit 1 in col 8? Put conjugate pair on 1 at r1c8 (0,7) & r5c8 (4,7)
    cands[_rc(0, 7)] = _mask(1, 4, 5)
    cands[_rc(4, 7)] = _mask(1, 4, 5)
    # Target r1c5 (0,4) sees both r1c1 (row 0) and r5c5 (col 4)
    assert find_w_wing(Board.from_candidates(vals, cands)) is None

    cands[_rc(0, 4)] = _mask(2, 4, 5)
    step = find_w_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.W_WING
    assert step.tier == 3
    assert step.eliminations == ((_rc(0, 4), 2),)

    # Link on second digit b=2 eliminating a=1: conjugate pair on 2 in col 7, target has 1
    vals2, cands2 = _blank_board(_mask(4, 5, 6))
    cands2[_rc(0, 0)] = _mask(1, 2)
    cands2[_rc(4, 4)] = _mask(1, 2)
    cands2[_rc(0, 7)] = _mask(2, 4, 5)
    cands2[_rc(4, 7)] = _mask(2, 4, 5)
    cands2[_rc(0, 4)] = _mask(1, 4, 5)
    step2 = find_w_wing(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.W_WING
    assert step2.eliminations == ((_rc(0, 4), 1),)


def test_xyz_wing_positive_and_negative() -> None:
    vals, cands = _blank_board(_mask(4, 5, 6))
    # Pivot r1c1 (0,0) {1,2,3}, wing1 r1c2 (0,1) {1,3} (same box 0 & row 0), wing2 r4c1 (3,0) {2,3} (col 0)
    cands[_rc(0, 0)] = _mask(1, 2, 3)
    cands[_rc(0, 1)] = _mask(1, 3)
    cands[_rc(3, 0)] = _mask(2, 3)
    # r4c2 (3,1) sees wing1 & wing2, NOT pivot -> must NOT eliminate!
    cands[_rc(3, 1)] = _mask(3, 4, 5)
    assert find_xyz_wing(Board.from_candidates(vals, cands)) is None

    # r2c1 (1,0) sees pivot (box 0 & col 0), wing1 (box 0), AND wing2 (col 0)
    cands[_rc(1, 0)] = _mask(3, 4, 5)
    step = find_xyz_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.XYZ_WING
    assert step.tier == 3
    assert step.eliminations == ((_rc(1, 0), 3),)


def test_ur_type1_type2_type4_and_4box_rejection() -> None:
    # Reject 4-box rectangle (rows 0, 3; cols 0, 3)
    vals4, cands4 = _blank_board(_mask(4, 5))
    cands4[_rc(0, 0)] = _mask(1, 2)
    cands4[_rc(0, 3)] = _mask(1, 2)
    cands4[_rc(3, 0)] = _mask(1, 2)
    cands4[_rc(3, 3)] = _mask(1, 2, 7)
    assert find_unique_rectangle(Board.from_candidates(vals4, cands4)) is None

    # UR Type 1 on 2-box rect (rows 0, 3; cols 0, 1) -> boxes 0 & 3
    vals1, cands1 = _blank_board(_mask(4, 5))
    cands1[_rc(0, 0)] = _mask(1, 2)
    cands1[_rc(0, 1)] = _mask(1, 2)
    cands1[_rc(3, 0)] = _mask(1, 2)
    cands1[_rc(3, 1)] = _mask(1, 2, 7)
    step1 = find_unique_rectangle(Board.from_candidates(vals1, cands1))
    assert step1 is not None
    assert step1.tech == Tech.UNIQUE_RECTANGLE
    assert step1.tier == 3
    assert step1.eliminations == ((_rc(3, 1), 1), (_rc(3, 1), 2))
    assert "Type 1" in step1.detail

    # UR Type 2: floor r1c1,r1c2 {1,2}; peering roofs r4c1,r4c2 {1,2,7}; target r4c5 has 7
    vals2, cands2 = _blank_board(_mask(4, 5, 6))
    cands2[_rc(0, 0)] = _mask(1, 2)
    cands2[_rc(0, 1)] = _mask(1, 2)
    cands2[_rc(3, 0)] = _mask(1, 2, 7)
    cands2[_rc(3, 1)] = _mask(1, 2, 7)
    # Add extra 1 & 2 in row 3 and box 3 so UR Type 4 doesn't trigger during Type 2 negative test
    cands2[_rc(3, 8)] = _mask(1, 2, 4, 5, 6)
    cands2[_rc(4, 0)] = _mask(1, 2, 4, 5, 6)
    assert find_unique_rectangle(Board.from_candidates(vals2, cands2)) is None
    cands2[_rc(3, 4)] = _mask(4, 7)
    step2 = find_unique_rectangle(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.UNIQUE_RECTANGLE
    assert step2.eliminations == ((_rc(3, 4), 7),)
    assert "Type 2" in step2.detail

    # UR Type 4 deterministic shared-unit order: roofs r4c1 & r4c2 share row 3 (u=3) AND box 3 (u=21)
    # Digit 1 is strong in box 3 (u=21) AND digit 2 is strong in row 3 (u=3).
    # Canonical ascending unit index order MUST pick row 3 (u=3) before box 3 (u=21), eliminating 1!
    vals4b, cands4b = _blank_board(_mask(4, 5, 6))
    cands4b[_rc(0, 0)] = _mask(1, 2)
    cands4b[_rc(0, 1)] = _mask(1, 2)
    cands4b[_rc(3, 0)] = _mask(1, 2, 7)
    cands4b[_rc(3, 1)] = _mask(1, 2, 8)  # different extras -> not Type 2
    # Add digit 1 elsewhere in row 3 (outside box 3) so 1 is NOT strong in row 3, only in box 3
    cands4b[_rc(3, 6)] = _mask(1, 4, 5, 6)
    # Add digit 2 elsewhere in box 3 (outside row 3) so 2 is NOT strong in box 3, only in row 3
    cands4b[_rc(4, 0)] = _mask(2, 4, 5, 6)
    step4 = find_unique_rectangle(Board.from_candidates(vals4b, cands4b))
    assert step4 is not None
    assert step4.tech == Tech.UNIQUE_RECTANGLE
    assert "Type 4" in step4.detail
    assert "r4" in step4.detail  # u=3 chosen before u=21 (b4)
    assert step4.eliminations == ((_rc(3, 0), 1), (_rc(3, 1), 1))


def test_naked_and_hidden_quad_tier3_mapping_and_single_unit_scope() -> None:
    # Naked Quad {1,2,3,4} in row 0 cells 0,1,2,3 (single-unit scope)
    vals, cands = _blank_board(_mask(5, 6, 7, 8, 9))
    cands[0] = _mask(1, 2)
    cands[1] = _mask(2, 3)
    cands[2] = _mask(3, 4)
    cands[3] = _mask(1, 4)
    assert find_naked_quad(Board.from_candidates(vals, cands)) is None

    cands[5] = _mask(1, 5, 6)
    step = find_naked_quad(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.NAKED_QUAD
    assert step.tier == 3  # explicitly verify tier=3 (not hardcoded to 2!)
    assert step.eliminations == ((5, 1),)

    # Hidden Quad {6,7,8,9} in row 0 cells 0,2,4,6
    valsh, candsh = _blank_board(_mask(1, 2, 3, 4, 5))
    candsh[0] = _mask(6, 7)
    candsh[2] = _mask(7, 8)
    candsh[4] = _mask(8, 9)
    candsh[6] = _mask(6, 9)
    assert find_hidden_quad(Board.from_candidates(valsh, candsh)) is None

    candsh[0] |= BIT[1]
    candsh[6] |= BIT[3]
    steph = find_hidden_quad(Board.from_candidates(valsh, candsh))
    assert steph is not None
    assert steph.tech == Tech.HIDDEN_QUAD
    assert steph.tier == 3  # explicitly verify tier=3 (not hardcoded to 2!)
    assert steph.eliminations == ((0, 1), (6, 3))


# ---- Tier 4 ----


def _single_digit_board(d: int, cells_with_d: list[int], filler: int = _mask(8, 9)) -> Board:
    """Create a board where ONLY cells_with_d carry candidate d; all others carry filler."""
    vals, cands = _blank_board(filler)
    for c in cells_with_d:
        cands[c] = filler | BIT[d]
    return Board.from_candidates(vals, cands)


def test_x_chain_positive_negative_and_shortest_tiebreak() -> None:
    # Negative: 3 copies of digit 1 in every active unit -> no strong links
    b_neg = _single_digit_board(1, [_rc(0, 0), _rc(0, 3), _rc(0, 6)])
    assert find_x_chain(b_neg, build_aux_views(b_neg)) is None

    # Positive depth-5 X-Chain on digit 1 (constructed so ONLY r1, r4, r8 have strong links):
    #   r1c1 = r1c6 - r4c6 = r4c7 - r8c7 = r8c2  => eliminates r3c2!=1 (sees r1c1 in b1, r8c2 in c2)
    #   All other units containing digit 1 have >= 3 cells (no pointing pairs / shorter chains).
    cells_x = [
        _rc(0, 0), _rc(0, 5),  # r1 strong (only 2)
        _rc(3, 5), _rc(3, 6),  # r4 strong (only 2)
        _rc(7, 6), _rc(7, 1),  # r8 strong (only 2)
        # Target r3c2 (2,1) sees r1c1 (b1) and r8c2 (c2)
        _rc(2, 1),
        # Break b1, b2, c2, c6, c7, and any new row/col/box pairs cleanly:
        _rc(1, 2), _rc(1, 4), _rc(1, 5), _rc(1, 8),  # r2: 4 cells
        _rc(2, 4), _rc(2, 7), _rc(2, 8),             # r3: 4 cells
        _rc(4, 1), _rc(4, 4), _rc(4, 6),             # r5: 3 cells
        _rc(5, 1), _rc(5, 4), _rc(5, 6),             # r6: 3 cells
        _rc(6, 4), _rc(6, 7), _rc(6, 8),             # r7: 3 cells
        _rc(8, 7),                                   # r9: 1 cell
        # Wait: b4 has (4,1),(5,1) -> add (4,2) & (5,2) to break b4 & c3? Better: move (4,1),(5,1)
    ]
    # Replace r5/r6/b4/b5/b6/b9 filler by verifying every unit has != 2 except r1, r4, r8:
    cells_x = [
        _rc(0, 0), _rc(0, 5),              # r1 = 2 (strong)
        _rc(3, 5), _rc(3, 6),              # r4 = 2 (strong)
        _rc(7, 6), _rc(7, 1),              # r8 = 2 (strong)
        _rc(2, 1),                         # target (sees r1c1 via b1 & r8c2 via c2)
        _rc(1, 0), _rc(1, 5), _rc(1, 6),   # r2 = 3
        _rc(2, 0), _rc(2, 5), _rc(2, 6),   # r3 = 3 (b1={r1c1,r2c1,r3c1,r3c2}=4, b2=3)
        _rc(4, 1), _rc(4, 5), _rc(4, 6),   # r5 = 3
        _rc(5, 1), _rc(5, 5), _rc(5, 6),   # r6 = 3 (b5=3, b6=3)
        _rc(6, 1), _rc(6, 6), _rc(6, 7),   # r7 = 3 (b7={r8c2,r7c2}, add r7c0)
        _rc(6, 0),                         # b7={r7c1,r7c2,r8c2}=3, c1=4, r7=4
        _rc(8, 6), _rc(8, 7), _rc(8, 8),   # r9 = 3 (b9=5, c8=2? add r8c8? no r8=2!)
    ]
    # Verify unit counts cleanly: replace (8,8) -> add (4,7),(5,7) so c8=4, r5=4, r6=4, b6=5.
    cells_x = [
        _rc(0, 0), _rc(0, 5),              # r1 = 2 (strong)
        _rc(3, 5), _rc(3, 6),              # r4 = 2 (strong)
        _rc(7, 6), _rc(7, 1),              # r8 = 2 (strong)
        _rc(2, 1),                         # target (sees r1c1 via b1 & r8c2 via c2)
        _rc(1, 0), _rc(1, 5), _rc(1, 6),   # r2 = 3
        _rc(2, 0), _rc(2, 5), _rc(2, 6),   # r3 = 3
        _rc(4, 1), _rc(4, 5), _rc(4, 6),   # r5 = 3
        _rc(5, 1), _rc(5, 5), _rc(5, 6),   # r6 = 3
        _rc(6, 0), _rc(6, 1), _rc(6, 6),   # r7 = 3
        _rc(8, 6), _rc(8, 7), _rc(8, 8),   # r9 = 3
        _rc(6, 7), _rc(6, 8),              # r7=5, c8=2? -> add (4,7),(4,8)
        _rc(4, 7), _rc(4, 8),              # r5=5, c8=3, c9=2? -> add (5,8)
        _rc(5, 8),                         # r6=4, c9=3
    ]
    # b4 currently has (4,1),(5,1) = 2 -> add (5,0) so b4=3, c1=5, r6=5
    cells_x.append(_rc(5, 0))
    # b3 currently has (1,6),(2,6) = 2 -> add (2,7) so b3=3, r3=4, c8=4
    cells_x.append(_rc(2, 7))
    # Check EVERY unit count on cells_x explicitly
    from tables import UNITS
    unit_counts = [sum(1 for c in u if c in cells_x) for u in UNITS]
    strong_units = [u_idx for u_idx, cnt in enumerate(unit_counts) if cnt == 2]
    assert strong_units == [0, 3, 7], f"Unexpected strong units: {strong_units}"

    bx = _single_digit_board(1, cells_x)
    step = find_x_chain(bx, build_aux_views(bx))
    assert step is not None
    assert step.tech == Tech.X_CHAIN
    assert step.tier == 4
    assert "[len=5]" in step.detail
    assert (_rc(2, 1), 1) in step.eliminations

    # Shortest-chain-first tie-break: add a depth-3 X-Chain starting at a LATER cell
    # (r4, r8 remain length-3? check with a clean unit-verified self-confirming odd cycle)
    b_self_cells = [
        _rc(0, 0), _rc(0, 5),  # r1 strong (only 2)
        _rc(3, 5), _rc(3, 1),  # r4 strong (only 2)
        _rc(2, 1),             # b1 strong with (0,0) (only 2)
        # Break c6, c2, r5, r6, r7, b2, b4, b5, b7, etc.
        _rc(4, 1), _rc(4, 5), _rc(4, 6),  # r5 = 3
        _rc(5, 1), _rc(5, 5), _rc(5, 6),  # r6 = 3
        _rc(6, 1), _rc(6, 5), _rc(6, 6),  # r7 = 3
        _rc(4, 2), _rc(5, 2), _rc(6, 2),  # b4=3+2 -> c3=3, b7=3+1
        _rc(4, 3), _rc(5, 3), _rc(6, 3),  # c4=3, b5=..., r5=5, r6=5, r7=5
    ]
    # Add (6,0)? Check strong units:
    b_self_cells = [
        _rc(0, 0), _rc(0, 5),              # r1 = 2 (strong)
        _rc(3, 5), _rc(3, 1),              # r4 = 2 (strong)
        _rc(2, 1),                         # b1 = 2 (strong with r1c1)
        _rc(4, 0), _rc(4, 1), _rc(4, 5),   # r5 = 3
        _rc(5, 0), _rc(5, 1), _rc(5, 5),   # r6 = 3
        _rc(6, 0), _rc(6, 1), _rc(6, 5),   # r7 = 3
        _rc(3, 3),                         # wait breaks r4! Don't touch r4.
    ]
    b_self_cells = [
        _rc(0, 0), _rc(0, 5),              # r1 = 2 (strong)
        _rc(3, 5), _rc(3, 1),              # r4 = 2 (strong)
        _rc(2, 1),                         # b1 = 2 (strong with r1c1)
        _rc(4, 1), _rc(4, 2), _rc(4, 5),   # r5 = 3
        _rc(5, 1), _rc(5, 2), _rc(5, 5),   # r6 = 3
        _rc(6, 1), _rc(6, 2), _rc(6, 5),   # r7 = 3
        _rc(4, 0), _rc(5, 0), _rc(6, 0),   # c1=4, b4=5, b7=3
        _rc(6, 4), _rc(5, 4), _rc(4, 4),   # c5=3, b5=5, b8=3
        _rc(6, 3),                         # breaks b8=2 -> b8=3, c4=1, r7=5
    ]
    # Check unit counts: only r1(0), r4(3), b1(18) should be strong!
    sc_counts = [sum(1 for c in u if c in b_self_cells) for u in UNITS]
    sc_strong = [u_idx for u_idx, cnt in enumerate(sc_counts) if cnt == 2]
    assert sc_strong == [0, 3, 18], f"Unexpected self-confirm strong units: {sc_strong}"

    b_sc = _single_digit_board(1, b_self_cells)
    step_sc = find_x_chain(b_sc, build_aux_views(b_sc))
    assert step_sc is not None
    assert step_sc.tech == Tech.X_CHAIN
    assert step_sc.tier == 4
    # Shortest-chain-first tie-break: the len=3 chain r1c1=r1c6-r4c6=r4c2 beats the len=5
    # self-confirming odd cycle r1c1=r1c6-r4c6=r4c2-r3c2=r1c1 (which is strictly longer).
    assert "[len=3]" in step_sc.detail
    assert step_sc.eliminations == ((_rc(2, 1), 1), (_rc(4, 0), 1), (_rc(5, 0), 1))


def test_xy_chain_positive_nonbivalue_target_and_negative() -> None:
    # 4-cell depth-7 XY-Chain:
    #   A = r1c1 {1, 2}  (start: 1)
    #   B = r1c4 {2, 3}  (shares r1 on 2)
    #   C = r4c4 {3, 4}  (shares c4 on 3)
    #   D = r4c2 {4, 1}  (shares r4 on 4; end: 1)
    #   Target: r2c2 (1, 1) is a NON-BIVALUE cell {1, 5, 6, 7} seeing A (box 1) and D (col 2)!
    #   Chain: r1c1(1) = r1c1(2) - r1c4(2) = r1c4(3) - r4c4(3) = r4c4(4) - r4c2(4) = r4c2(1)
    #   Note: A and D do NOT share a row/col, wait A=r1c1 and D=r4c2 are in different boxes?
    #   Box of r2c2 is b1 (same as r1c1), col of r2c2 is c2 (same as r4c2)!
    #   Check there's no shorter 3-cell XY-Wing: digits are {1,2},{2,3},{3,4},{4,1} (4 digits!).
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(0, 3)] = _mask(2, 3)
    cands[_rc(3, 3)] = _mask(3, 4)
    cands[_rc(3, 1)] = _mask(4, 1)
    # Non-bivalue target (4 candidates!) seeing both r1c1 (b1) and r4c2 (c2)
    target = _rc(1, 1)
    cands[target] = _mask(1, 5, 6, 7)

    b = Board.from_candidates(vals, cands)
    step = find_xy_chain(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.XY_CHAIN
    assert step.tier == 4
    assert "[len=7]" in step.detail
    assert step.eliminations == ((target, 1),)

    # Negative: break the link between B and C (change C from {3,4} to {5,4})
    cands_neg = list(cands)
    cands_neg[_rc(3, 3)] = _mask(5, 4)
    b_neg = Board.from_candidates(vals, cands_neg)
    assert find_xy_chain(b_neg, build_aux_views(b_neg)) is None


def test_aic_type2_different_digit_and_cell_reduction() -> None:
    # AIC Type 2 (different-digit endpoints in same cell):
    #   Start (0,0)(1) [r1c1=1] --strong unit r1--> (0,4)(1)
    #   --weak cell r1c5--> (0,4)(2)
    #   --strong unit c5--> (3,4)(2)
    #   So (r1c1(1) ∨ r4c5(2)).
    #   Wait: r1c1 and r4c5 don't see each other! For Type 2 (different-digit weak link),
    #   endpoints must be in the SAME cell, e.g. r1c1(1) and r1c1(2):
    #   In r1c1: {1, 2, 5, 6} (4 candidates, NOT bivalue).
    #   (0,0)(1) = (0,4)(1)  [r1 strong on 1]
    #   - (0,4)(2)           [same cell r1c5]
    #   = (3,4)(2)           [c5 strong on 2]
    #   - (3,0)(2)           [r4 weak on 2]
    #   = (0,0)(2)           [c1 strong on 2]
    #   Wait: endpoints (0,0)(1) and (0,0)(2) are BOTH in r1c1!
    #   Their common weak neighbors inside r1c1 are (0,0)(5) and (0,0)(6) -> CELL REDUCTION!
    #   Also any cell seeing (0,0) on 1 or 2? No, only same cell sees both distinct digits.
    vals, cands = _blank_board(_mask(7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2, 5, 6)
    cands[_rc(0, 4)] = _mask(1, 2, 7, 8)
    cands[_rc(3, 4)] = _mask(2, 7, 8, 9)
    cands[_rc(3, 0)] = _mask(2, 7, 8, 9)

    b = Board.from_candidates(vals, cands)
    step = find_aic(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.AIC
    assert step.tier == 4
    assert (_rc(0, 0), 5) in step.eliminations
    assert (_rc(0, 0), 6) in step.eliminations

    # Verify Type 2 cross-digit peer elimination:
    #   If endpoints are r1c1(1) and r4c1(2), common weak neighbor is r1c1(2) AND r4c1(1)!
    #   Let's build depth-3 AIC between r1c1(1) and r4c1(2):
    #     r1c1(1) = r1c5(1) - r1c5(2) = r4c5(2) -> endpoints share? No, r4c5(2) sees r4c1(2)
    #     Better: r1c1(1) = r1c5(1) - r1c5(2) = r1c5(2)? no, add r1c5 bivalue? No, make r4c1(2) end:
    #     r1c1(1) = r1c5(1) - r4c5(1) = r4c5(2) [bivalue r4c5={1,2}] -> endpoint r4c5(2) sees r4c5(1) & r4c1(2), not r1c1(1).
    #     Make endpoint r1c4(2) see r1c1(2) (same digit), wait:
    #     To eliminate (c_s, d_t) AND (c_t, d_s) where c_s != c_t share a unit and d_s != d_t:
    #       c_s = r1c1, c_t = r4c1 (same col c1), d_s = 1, d_t = 2.
    #       r1c1(1) = r1c5(1) - r4c5(1) = r4c5(2) - r4c1(2)? no, ends OFF.
    #       Add bivalue r4c1={2,3} and strong r4c5(2)=r4c1(2):
    #       r1c1(1) = r1c5(1) - r1c5(2) = r4c5(2) - ... -> if c1 weak 2:
    #       r1c1(1) = r1c5(1) - r1c5(3) = r1c5(3)...
    #       Easiest: r1c1(1) = r1c5(1) - r1c5(2) = r4c5(2) - r4c1(2) ... -> use r1c1 {1,2,7}, r4c1 {1,2,8}.
    #       Connect r1c1(1) to r4c1(2) in 3 links:
    #         r1c1(1) = r1c5(1) - r4c1(1)? no.
    #         r1c1(1) = r4c1(1) [c1 strong on 1] - r4c1(3) [cell] = r4c1(2)? (need bivalue)
    #       5 links:
    #         r1c1(1) = r1c5(1) - r1c5(2) = r1c5? no.
    #         r1c1(1) = r1c5(1) - r4c5(1) = r4c5(3) [bivalue] - r4c1(3) = r4c1(2) [bivalue]!
    vals2, cands2 = _blank_board(_mask(7, 8, 9))
    cands2[_rc(0, 0)] = _mask(1, 2, 7, 8)  # s = r1c1(1)
    cands2[_rc(0, 4)] = _mask(1, 7, 8, 9)  # r1 strong on 1
    cands2[_rc(3, 4)] = _mask(1, 3)        # bivalue {1, 3}
    cands2[_rc(3, 0)] = _mask(1, 2, 3)     # non-bivalue containing 1,2,3 (break c1 strong on 1 with r6c1)
    cands2[_rc(5, 0)] = _mask(1, 7, 8, 9)  # extra 1 in c1
    cands2[_rc(3, 8)] = _mask(2, 7, 8, 9)  # wait: need strong r4c1(3)=r4c1(2)? no, r4c1 has 3 cands!
    # Make r4c1(3) = r4c1(2) impossible; use strong unit r4 on 2? Use bivalue r4c1={2,3} and target r1c1(2):
    # Wait: if r4c1={2,3} and r1c1={1,2,7}, then r4c1(2) and r1c1(1) eliminate r1c1(2)!
    # Because r1c1(2) is weak to r1c1(1) (same cell) AND weak to r4c1(2) (same col c1)!
    cands2[_rc(3, 0)] = _mask(2, 3)        # bivalue {2, 3}; target is r1c1(2)!
    cands2[_rc(5, 0)] = _mask(7, 8, 9)     # remove extra 1
    cands2[_rc(4, 0)] = _mask(1, 7, 8, 9)  # keep c1 weak on 1
    b2 = Board.from_candidates(vals2, cands2)
    step2 = find_aic(b2, build_aux_views(b2))
    assert step2 is not None
    assert step2.tech == Tech.AIC
    assert step2.tier == 4
    assert (_rc(0, 0), 2) in step2.eliminations


def test_als_xz_singly_linked_and_pair_order() -> None:
    # Singly-linked ALS-XZ:
    #   ALS A (size 1): r1c1 {1, 2}
    #   ALS B (size 2): r1c5 {1, 3}, r2c5 {2, 3}  -> wait {1,2,3} in c5!
    #   Wait: r1c5 sees r1c1 (row 1), r2c5 does NOT see r1c1.
    #   Digit 1 is in A={r1c1} and B={r1c5} -> r1c1 sees r1c5 -> RCC x = 1!
    #   Digit 2 is in A={r1c1} and B={r2c5} -> r1c1 does NOT see r2c5 -> Z = 2!
    #   Wait: any cell seeing r1c1 AND r2c5? r1c5 (in B) and r2c1 (box 1 with r1c1, row 2 with r2c5)!
    #   Target: r2c1 (1, 0) has candidate 2 -> eliminated!
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(0, 4)] = _mask(1, 3)
    cands[_rc(1, 4)] = _mask(2, 3)
    cands[_rc(1, 0)] = _mask(2, 4, 5, 6)  # target seeing A(r1c1) and B's 2-cell(r2c5)

    b = Board.from_candidates(vals, cands)
    step = find_als_xz(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.ALS_XZ
    assert step.tier == 4
    assert "Singly-linked" in step.detail
    assert "RCC=1" in step.detail
    assert step.eliminations == ((_rc(1, 0), 2),)

    # Negative: break RCC by giving r2c5 digit 1 (r1c1 does not see r2c5)
    cands_neg = list(cands)
    cands_neg[_rc(1, 4)] = _mask(1, 2, 3)
    # Also make B size 3? No, {1,2,3} in 2 cells is only 3 cands (still size 2 ALS!),
    # now neither 1 nor 2 is an RCC because r1c1 can't see r2c5.
    b_neg = Board.from_candidates(vals, cands_neg)
    assert find_als_xz(b_neg, build_aux_views(b_neg)) is None


def test_als_xz_doubly_linked() -> None:
    # Doubly-linked ALS-XZ in DIFFERENT boxes (so no smaller box-based pair precedes it):
    #   ALS A (size 2, row 1): r1c1 {1, 4}, r1c2 {2, 4}  -> cands {1, 2, 4}
    #   ALS B (size 2, row 4): r4c1 {1, 5}, r4c2 {2, 5}  -> cands {1, 2, 5}
    #   RCCs: 1 (r1c1 sees r4c1 in c1) AND 2 (r1c2 sees r4c2 in c2) -> {1, 2}!
    #   Targets:
    #     - RCC 1 in r7c1 (sees all 1s in A & B) -> eliminated!
    #     - Non-RCC 4 of A in r1c8 (sees all 4s in A) -> eliminated!
    #     - Non-RCC 5 of B in r4c8 (sees all 5s in B) -> eliminated!
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 4)
    cands[_rc(0, 1)] = _mask(2, 4)
    cands[_rc(3, 0)] = _mask(1, 5)
    cands[_rc(3, 1)] = _mask(2, 5)
    cands[_rc(6, 0)] = _mask(1, 6, 7, 8)  # sees 1-cells in A & B
    cands[_rc(0, 7)] = _mask(4, 6, 7, 8)  # sees 4-cells in A (non-RCC)
    cands[_rc(3, 7)] = _mask(5, 6, 7, 8)  # sees 5-cells in B (non-RCC)

    b = Board.from_candidates(vals, cands)
    step = find_als_xz(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.ALS_XZ
    assert step.tier == 4
    assert "Doubly-linked" in step.detail
    assert "RCC={1,2}" in step.detail
    assert (_rc(6, 0), 1) in step.eliminations
    assert (_rc(0, 7), 4) in step.eliminations
    assert (_rc(3, 7), 5) in step.eliminations

    # Verify cross-elimination into partner ALS (r1c4!=4):
    #   A (size 2, r1/b1): r1c1 {1, 2, 4}, r1c2 {1, 2, 4}            -> cands {1, 2, 4}
    #   B (size 4, b2)   : r1c4 {1, 4, 5}, r1c5 {1, 2, 5},
    #                      r2c4 {4, 5, 6}, r2c5 {4, 5, 6}            -> cands {1, 2, 4, 5, 6}
    #   (Zero size-1 ALSs anywhere; zero smaller pairs hit!)
    #   RCCs: 1 (r1) and 2 (r1). Digit 4 is NOT an RCC because r2c4/r2c5 don't see A,
    #   yet r1c4 (inside B!) sees ALL 4-cells of A -> doubly-linked eliminates r1c4 != 4!
    vals_c, cands_c = _blank_board(_mask(7, 8, 9))
    cands_c[_rc(0, 0)] = _mask(1, 2, 4)
    cands_c[_rc(0, 1)] = _mask(1, 2, 4)
    cands_c[_rc(0, 3)] = _mask(1, 4, 5)
    cands_c[_rc(0, 4)] = _mask(1, 2, 5)
    cands_c[_rc(1, 3)] = _mask(4, 5, 6)
    cands_c[_rc(1, 4)] = _mask(4, 5, 6)
    bc = Board.from_candidates(vals_c, cands_c)
    step_c = find_als_xz(bc, build_aux_views(bc))
    assert step_c is not None
    assert step_c.tech == Tech.ALS_XZ
    assert "Doubly-linked" in step_c.detail
    assert "RCC={1,2}" in step_c.detail
    assert (_rc(0, 3), 4) in step_c.eliminations


def test_tier4_lazy_aux_views() -> None:
    # Build a board with an X-Chain so find_x_chain hits; ALS list MUST remain unbuilt
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(0, 3)] = _mask(2, 3)
    cands[_rc(3, 3)] = _mask(3, 4)
    cands[_rc(3, 1)] = _mask(4, 1)
    cands[_rc(1, 1)] = _mask(1, 5, 6, 7)

    b = Board.from_candidates(vals, cands)
    aux = build_aux_views(b)
    assert aux.has_als is False
    step = find_xy_chain(b, aux)
    assert step is not None
    assert aux.has_als is False

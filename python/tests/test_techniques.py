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
    find_bug_plus_one,
    find_empty_rectangle,
    find_finned_swordfish,
    find_finned_x_wing,
    find_hidden_quad,
    find_jellyfish,
    find_naked_quad,
    find_skyscraper,
    find_swordfish,
    find_two_string_kite,
    find_unique_rectangle,
    find_w_wing,
    find_wxyz_wing,
    find_x_wing,
    find_xy_wing,
    find_xyz_wing,
)
from techniques.tier4 import (
    _build_grouped_digit_graph,
    _grouped_x_chain_endpoint_step,
    build_aux_views,
    find_aic,
    find_als_xy_wing,
    find_als_xz,
    find_grouped_x_chain,
    find_sue_de_coq,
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
    vals2, cands2 = _blank_board(_mask(4, 5, 6, 8, 9))
    cands2[_rc(0, 0)] = _mask(1, 2)
    cands2[_rc(0, 1)] = _mask(1, 2)
    cands2[_rc(3, 0)] = _mask(1, 2, 7)
    cands2[_rc(3, 1)] = _mask(1, 2, 7)
    # Add extra 1 & 2 in row 3 and box 3 so UR Type 4 doesn't trigger during Type 2 negative test
    cands2[_rc(3, 8)] = _mask(1, 2, 4, 5, 6, 8, 9)
    cands2[_rc(4, 0)] = _mask(1, 2, 4, 5, 6, 8, 9)
    assert find_unique_rectangle(Board.from_candidates(vals2, cands2)) is None
    cands2[_rc(3, 4)] = _mask(4, 5, 6, 7, 8, 9)
    step2 = find_unique_rectangle(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.UNIQUE_RECTANGLE
    assert step2.eliminations == ((_rc(3, 4), 7),)
    assert "Type 2" in step2.detail

    # UR Type 4 deterministic shared-unit order: roofs r4c1 & r4c2 share row 3 (u=3) AND box 3 (u=21)
    # Digit 1 is strong in box 3 (u=21) AND digit 2 is strong in row 3 (u=3).
    # Canonical ascending unit index order MUST pick row 3 (u=3) before box 3 (u=21), eliminating 1!
    vals4b, cands4b = _blank_board(_mask(4, 5, 6, 9))
    cands4b[_rc(0, 0)] = _mask(1, 2)
    cands4b[_rc(0, 1)] = _mask(1, 2)
    cands4b[_rc(3, 0)] = _mask(1, 2, 7)
    cands4b[_rc(3, 1)] = _mask(1, 2, 8)  # different extras -> not Type 2
    # Add digit 1 elsewhere in row 3 (outside box 3) so 1 is NOT strong in row 3, only in box 3
    cands4b[_rc(3, 6)] = _mask(1, 4, 5, 6, 9)
    # Add digit 2 elsewhere in box 3 (outside row 3) so 2 is NOT strong in box 3, only in row 3
    cands4b[_rc(4, 0)] = _mask(2, 4, 5, 6, 9)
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


# ---- Extended Tier 3 & Tier 4 Detectors ----


def test_finned_and_sashimi_x_wing() -> None:
    # 1. Row-based Finned X-Wing on d=5: r0={c0,c4}, r3={c0,c4,c2(fin in b3)} -> elim r4c0, r5c0
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 0)] |= BIT[5]
    cands[_rc(0, 4)] |= BIT[5]
    cands[_rc(3, 0)] |= BIT[5]
    cands[_rc(3, 4)] |= BIT[5]
    cands[_rc(3, 2)] |= BIT[5]  # fin in box 3 (stack 0)
    # Negative: no target in box 3 on col 0
    assert find_finned_x_wing(Board.from_candidates(vals, cands)) is None

    cands[_rc(4, 0)] |= BIT[5]
    cands[_rc(5, 0)] |= BIT[5]
    step = find_finned_x_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.FINNED_X_WING
    assert step.tier == 3
    assert "Finned X-Wing" in step.detail
    assert step.eliminations == ((_rc(4, 0), 5), (_rc(5, 0), 5))

    # 2. Row-based Sashimi X-Wing: remove (3,0) so cover col in fin box is absent on r_fin
    cands_s = list(cands)
    cands_s[_rc(3, 0)] &= ALL ^ BIT[5]
    step_s = find_finned_x_wing(Board.from_candidates(vals, cands_s))
    assert step_s is not None
    assert step_s.tech == Tech.FINNED_X_WING
    assert "Sashimi X-Wing" in step_s.detail
    assert step_s.eliminations == ((_rc(4, 0), 5), (_rc(5, 0), 5))

    # 3. Negative: fins span 2 stacks (c2 in stack 0 AND c7 in stack 2) -> None
    #    (Also break col-based finned X-Wing on [c1, c5] by adding rows 7, 8 to col 4)
    cands_2box = list(cands)
    cands_2box[_rc(3, 7)] |= BIT[5]
    cands_2box[_rc(7, 4)] |= BIT[5]
    cands_2box[_rc(8, 4)] |= BIT[5]
    assert find_finned_x_wing(Board.from_candidates(vals, cands_2box)) is None

    # 4. Negative: fin in stack 2 (c7), but base cols {c0,c4} have no col in stack 2 (fast filter)
    vals_ff, cands_ff = _blank_board(_mask(1, 2))
    cands_ff[_rc(0, 0)] |= BIT[5]
    cands_ff[_rc(0, 4)] |= BIT[5]
    cands_ff[_rc(3, 0)] |= BIT[5]
    cands_ff[_rc(3, 4)] |= BIT[5]
    cands_ff[_rc(3, 7)] |= BIT[5]
    cands_ff[_rc(4, 0)] |= BIT[5]
    assert find_finned_x_wing(Board.from_candidates(vals_ff, cands_ff)) is None

    # 5. Col-based Finned X-Wing on d=6: c0={r0,r4}, c3={r0,r4,r2(fin in b1)} -> elim r0c4, r0c5
    vals_c, cands_c = _blank_board(_mask(1, 2))
    cands_c[_rc(0, 0)] |= BIT[6]
    cands_c[_rc(4, 0)] |= BIT[6]
    cands_c[_rc(0, 3)] |= BIT[6]
    cands_c[_rc(4, 3)] |= BIT[6]
    cands_c[_rc(2, 3)] |= BIT[6]  # fin in band 0, box 1
    cands_c[_rc(0, 4)] |= BIT[6]  # target in box 1 on row 0
    cands_c[_rc(0, 5)] |= BIT[6]  # second target (also breaks row-based eligibility)
    cands_c[_rc(4, 7)] |= BIT[6]  # break row 4 as clean row
    step_c = find_finned_x_wing(Board.from_candidates(vals_c, cands_c))
    assert step_c is not None
    assert step_c.tech == Tech.FINNED_X_WING
    assert "Finned X-Wing" in step_c.detail
    assert step_c.eliminations == ((_rc(0, 4), 6), (_rc(0, 5), 6))


def test_finned_and_sashimi_swordfish() -> None:
    # 1. Row-based Finned Swordfish on d=5: r0={c0,c4}, r3={c4,c7}, r6={c0,c7,c2(fin)} -> elim r7c0, r8c0
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 0)] |= BIT[5]
    cands[_rc(0, 4)] |= BIT[5]
    cands[_rc(3, 4)] |= BIT[5]
    cands[_rc(3, 7)] |= BIT[5]
    cands[_rc(6, 0)] |= BIT[5]
    cands[_rc(6, 7)] |= BIT[5]
    cands[_rc(6, 2)] |= BIT[5]  # fin in box 6 (stack 0)
    assert find_finned_swordfish(Board.from_candidates(vals, cands)) is None

    cands[_rc(7, 0)] |= BIT[5]
    cands[_rc(8, 0)] |= BIT[5]
    step = find_finned_swordfish(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.FINNED_X_WING
    assert step.tier == 3
    assert "Finned Swordfish" in step.detail
    assert step.eliminations == ((_rc(7, 0), 5), (_rc(8, 0), 5))

    # 2. Sashimi Swordfish (drop (6,0))
    cands_s = list(cands)
    cands_s[_rc(6, 0)] &= ALL ^ BIT[5]
    step_s = find_finned_swordfish(Board.from_candidates(vals, cands_s))
    assert step_s is not None
    assert step_s.tech == Tech.FINNED_X_WING
    assert "Sashimi Swordfish" in step_s.detail
    assert step_s.eliminations == ((_rc(7, 0), 5), (_rc(8, 0), 5))

    # 3. Negative: fins in 2 stacks -> None
    #    (Also break col-based finned swordfish on [c1, c5, c8] by expanding col 4 to 4 rows)
    cands_bad = list(cands)
    cands_bad[_rc(6, 5)] |= BIT[5]
    cands_bad[_rc(1, 4)] |= BIT[5]
    cands_bad[_rc(5, 4)] |= BIT[5]
    assert find_finned_swordfish(Board.from_candidates(vals, cands_bad)) is None

    # 4. Col-based Finned Swordfish on d=4
    vals_c, cands_c = _blank_board(_mask(1, 2))
    cands_c[_rc(0, 0)] |= BIT[4]
    cands_c[_rc(4, 0)] |= BIT[4]
    cands_c[_rc(4, 3)] |= BIT[4]
    cands_c[_rc(7, 3)] |= BIT[4]
    cands_c[_rc(0, 6)] |= BIT[4]
    cands_c[_rc(7, 6)] |= BIT[4]
    cands_c[_rc(2, 6)] |= BIT[4]  # fin in band 0, box 2
    cands_c[_rc(0, 7)] |= BIT[4]  # target in box 2 on row 0
    cands_c[_rc(0, 8)] |= BIT[4]  # second target
    # Break row-based fish cleanly (row 0 has 4 cols, row 4 has 2, row 7 has 2, row 2 has 1)
    cands_c[_rc(4, 8)] |= BIT[4]
    cands_c[_rc(7, 8)] |= BIT[4]
    # Add col 8 extra rows so col 8 isn't clean? col 8 has {0,4,7} which forms basic swordfish!
    # Put extra 4s on col 1 & col 2 in row 4/7 instead of col 8:
    vals_c, cands_c = _blank_board(_mask(1, 2))
    cands_c[_rc(0, 0)] |= BIT[4]
    cands_c[_rc(4, 0)] |= BIT[4]
    cands_c[_rc(4, 3)] |= BIT[4]
    cands_c[_rc(7, 3)] |= BIT[4]
    cands_c[_rc(0, 6)] |= BIT[4]
    cands_c[_rc(7, 6)] |= BIT[4]
    cands_c[_rc(2, 6)] |= BIT[4]  # fin in band 0, box 2
    cands_c[_rc(0, 7)] |= BIT[4]  # target in box 2 on row 0
    cands_c[_rc(0, 8)] |= BIT[4]  # second target (row 0 now has 4 cols)
    # Give row 4 and row 7 4 candidates each in distinct unused cols so no row-based fish exists
    for col_extra in (1, 2):
        cands_c[_rc(4, col_extra)] |= BIT[4]
    for col_extra in (4, 5):
        cands_c[_rc(7, col_extra)] |= BIT[4]
    step_c = find_finned_swordfish(Board.from_candidates(vals_c, cands_c))
    assert step_c is not None
    assert step_c.tech == Tech.FINNED_X_WING
    assert "Finned Swordfish" in step_c.detail
    assert step_c.eliminations == ((_rc(0, 7), 4), (_rc(0, 8), 4))


def test_jellyfish_row_col_and_negative() -> None:
    # 1. Row-based 4x4 Jellyfish on d=5 in rows (0, 2, 5, 7) and cols (1, 3, 6, 8)
    vals, cands = _blank_board(_mask(1, 2))
    cands[_rc(0, 1)] |= BIT[5]
    cands[_rc(0, 3)] |= BIT[5]
    cands[_rc(2, 3)] |= BIT[5]
    cands[_rc(2, 6)] |= BIT[5]
    cands[_rc(5, 6)] |= BIT[5]
    cands[_rc(5, 8)] |= BIT[5]
    cands[_rc(7, 1)] |= BIT[5]
    cands[_rc(7, 6)] |= BIT[5]
    cands[_rc(7, 8)] |= BIT[5]
    # Negative: no target outside base rows
    assert find_jellyfish(Board.from_candidates(vals, cands)) is None

    cands[_rc(1, 1)] |= BIT[5]
    cands[_rc(8, 8)] |= BIT[5]
    step = find_jellyfish(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.JELLYFISH
    assert step.tier == 3
    assert "Jellyfish" in step.detail
    assert step.eliminations == ((_rc(1, 1), 5), (_rc(8, 8), 5))

    # 2. Negative: add a 5th cover column in row 7 -> union has 5 cols != 4
    cands_5 = list(cands)
    cands_5[_rc(7, 4)] |= BIT[5]
    assert find_jellyfish(Board.from_candidates(vals, cands_5)) is None

    # 3. Col-based 4x4 Jellyfish on d=3 (break row-based eligibility via 5+ cands in cover rows)
    vals2, cands2 = _blank_board(_mask(1, 2))
    cands2[_rc(0, 1)] |= BIT[3]
    cands2[_rc(2, 1)] |= BIT[3]
    cands2[_rc(2, 3)] |= BIT[3]
    cands2[_rc(5, 3)] |= BIT[3]
    cands2[_rc(5, 6)] |= BIT[3]
    cands2[_rc(7, 6)] |= BIT[3]
    cands2[_rc(0, 8)] |= BIT[3]
    cands2[_rc(7, 8)] |= BIT[3]
    # Targets in row 0 outside cols {1,3,6,8} (also gives row 0 five candidates)
    cands2[_rc(0, 0)] |= BIT[3]
    cands2[_rc(0, 4)] |= BIT[3]
    cands2[_rc(0, 7)] |= BIT[3]
    step2 = find_jellyfish(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.JELLYFISH
    assert step2.eliminations == ((_rc(0, 0), 3), (_rc(0, 4), 3), (_rc(0, 7), 3))


def test_ur_type3_pair_triple_guard_and_order() -> None:
    # 1. UR Type 3 Naked Pair (m=1, k=2):
    #    Floor r1c1,r1c2={1,2}; roofs r4c1={1,2,3}, r4c2={1,2,6}; partner r4c5={3,6}; target r4c8
    #    Use 4-digit filler {4,5,8,9} (disjoint from {1,2,3,6,7}; union with extras >= 6 > 4).
    vals, cands = _blank_board(_mask(4, 5, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2)
    cands[_rc(0, 1)] = _mask(1, 2)
    cands[_rc(3, 0)] = _mask(1, 2, 3)
    cands[_rc(3, 1)] = _mask(1, 2, 6)
    # Break UR Type 4 in r4 and b4 by placing 1 & 2 outside roofs in both units
    cands[_rc(3, 8)] = _mask(1, 2, 4, 5, 8, 9)
    cands[_rc(4, 0)] = _mask(1, 2, 4, 5, 8, 9)
    # Target cell r4c8 has extra digits 3, 6
    cands[_rc(3, 7)] = _mask(3, 6, 4, 5, 8, 9)

    # Negative (deadly-digit guard): partner r4c5 contains deadly digit 1 -> MUST NOT fire
    cands[_rc(3, 4)] = _mask(1, 3, 6)
    assert find_unique_rectangle(Board.from_candidates(vals, cands)) is None

    # Positive (Naked Pair): partner r4c5={3,6} has no deadly digits -> eliminates 3,6 from r4c8
    cands[_rc(3, 4)] = _mask(3, 6)
    step = find_unique_rectangle(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.UNIQUE_RECTANGLE
    assert step.tier == 3
    assert "Type 3" in step.detail
    assert step.eliminations == ((_rc(3, 7), 3), (_rc(3, 7), 6))

    # 2. UR Type 3 Naked Triple (m=2, k=3): partners r4c5={3,7}, r4c6={6,7} -> elim 3,6,7 from r4c8
    cands3 = list(cands)
    cands3[_rc(3, 4)] = _mask(3, 7)
    cands3[_rc(3, 5)] = _mask(6, 7)
    cands3[_rc(3, 7)] = _mask(3, 6, 7, 4, 5, 8, 9)
    step3 = find_unique_rectangle(Board.from_candidates(vals, cands3))
    assert step3 is not None
    assert "Type 3" in step3.detail
    assert step3.eliminations == ((_rc(3, 7), 3), (_rc(3, 7), 6), (_rc(3, 7), 7))

    # 3. Canonical order Type 3 beats Type 4 when both apply on the same board
    cands_ord = list(cands)
    cands_ord[_rc(3, 8)] = _mask(2, 4, 5, 8, 9)  # now digit 1 is strong in r4 -> Type 4 also valid!
    step_ord = find_unique_rectangle(Board.from_candidates(vals, cands_ord))
    assert step_ord is not None
    assert "Type 3" in step_ord.detail


def test_sue_de_coq_classic_extended_orphan_negative_and_tiebreak() -> None:
    def _sdc_board(spec: dict[int, int]) -> Board:
        vals = [9] * 81
        cands = [BIT[9]] * 81
        for cell, cm in spec.items():
            vals[cell] = 0
            cands[cell] = cm
        return Board.from_candidates(vals, cands)

    # 1. Classic 2-cell intersection SDC:
    #    b0 / r0: I={r1c1,r1c2} cands={1,2,3,4}, L={r1c5}={1,2}, B={r2c1}={3,4}
    base_spec = {
        _rc(0, 0): _mask(1, 2, 3),
        _rc(0, 1): _mask(2, 3, 4),
        _rc(0, 4): _mask(1, 2),
        _rc(1, 0): _mask(3, 4),
    }
    # Negative: no target in r0 or b0
    b_neg = _sdc_board(base_spec)
    assert find_sue_de_coq(b_neg, build_aux_views(b_neg)) is None

    # Add line target r1c8 (has 1,2) and box target r3c3 (has 3,4)
    pos_spec = dict(base_spec)
    pos_spec[_rc(0, 7)] = _mask(1, 2, 7, 8)
    pos_spec[_rc(2, 2)] = _mask(3, 4, 7, 8)
    b = _sdc_board(pos_spec)
    step = find_sue_de_coq(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.SUE_DE_COQ
    assert step.tier == 4
    assert step.eliminations == (
        (_rc(0, 7), 1),
        (_rc(0, 7), 2),
        (_rc(2, 2), 3),
        (_rc(2, 2), 4),
    )

    # 2. Negative: C_L & C_B != 0 (digit 3 shared between L and B)
    sh_spec = dict(pos_spec)
    sh_spec[_rc(0, 4)] = _mask(1, 2, 3)
    b_sh = _sdc_board(sh_spec)
    assert find_sue_de_coq(b_sh, build_aux_views(b_sh)) is None

    # 3. Extended SDC (extra candidate 5 outside C_I inside 2-cell L):
    #    I={r1c1,r1c2} {1,2,3,4}, L={r1c4={1,5}, r1c5={2,5}} (c_l={1,2,5}, |c_l\c_i|=1 <= sl-1),
    #    B={r2c1}={3,4} -> |U|=5 = 2+2+1 -> elim {1,2,5} from r1c9 and {3,4} from r3c2
    ext_spec = {
        _rc(0, 0): _mask(1, 2, 3),
        _rc(0, 1): _mask(2, 3, 4),
        _rc(0, 3): _mask(1, 5),
        _rc(0, 4): _mask(2, 5),
        _rc(1, 0): _mask(3, 4),
        _rc(0, 8): _mask(1, 5, 7, 8),
        _rc(2, 1): _mask(4, 7, 8),
    }
    be = _sdc_board(ext_spec)
    step_e = find_sue_de_coq(be, build_aux_views(be))
    assert step_e is not None
    assert step_e.tech == Tech.SUE_DE_COQ
    assert step_e.eliminations == ((_rc(0, 8), 1), (_rc(0, 8), 5), (_rc(2, 1), 4))

    # 4. Orphan intersection digit elimination (3-cell I={1,2,3,4,5}, L={1,2}, B={3,4}, orphan=5):
    orp_spec = {
        _rc(0, 0): _mask(1, 2, 5),
        _rc(0, 1): _mask(2, 3, 5),
        _rc(0, 2): _mask(3, 4, 5),
        _rc(0, 4): _mask(1, 2),
        _rc(1, 0): _mask(3, 4),
        _rc(0, 8): _mask(5, 7, 8),
        _rc(2, 1): _mask(5, 7, 8),
    }
    bo = _sdc_board(orp_spec)
    step_o = find_sue_de_coq(bo, build_aux_views(bo))
    assert step_o is not None
    assert step_o.tech == Tech.SUE_DE_COQ
    assert step_o.eliminations == ((_rc(0, 8), 5), (_rc(2, 1), 5))

    # 5. Canonical enumeration order tie-break: size-1 L at later cell (r1c7={1,2}) MUST beat
    #    size-2 extended L at earlier cells (r1c4={1,5}, r1c5={2,5}) because sizes run 1 -> 2 -> 3
    tb_spec = dict(ext_spec)
    tb_spec[_rc(0, 6)] = _mask(1, 2)
    btb = _sdc_board(tb_spec)
    step_tb = find_sue_de_coq(btb, build_aux_views(btb))
    assert step_tb is not None
    assert "L=[r1c7]" in step_tb.detail


def test_als_xy_wing_external_pivot_target_and_negatives() -> None:
    # Use 6-digit filler {4,5,6,7,8,9} (or ALL) so untouched filler cells never form ALSs (max 5 cands).
    # 1. External target + size-1/2 ALS-XY-Wing:
    vals, cands = _blank_board(_mask(4, 5, 6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 3)
    cands[_rc(0, 1)] = _mask(2, 3)
    cands[_rc(0, 4)] = _mask(1, 3)
    cands[_rc(3, 1)] = _mask(2, 3)
    cands[_rc(3, 4)] = _mask(3, 4, 5, 6, 7, 8)
    b = Board.from_candidates(vals, cands)
    step = find_als_xy_wing(b, build_aux_views(b))
    assert step is not None
    assert step.tech == Tech.ALS_XY_WING
    assert step.tier == 4
    assert (_rc(3, 4), 3) in step.eliminations

    # 2. Pure target-inside-pivot-C check (multi-cell ALSs; no external targets exist):
    #    C = [r1c1={1,3,4}, r1c2={2,3,4}, r1c3={1,2,4}] (3 cells, {1,2,3,4})
    #    A = [r1c5={1,3,5}, r1c6={1,3,5}] (2 cells, {1,3,5}, RCC x=1 with C in r1)
    #    B = [r2c1={2,3,6}, r2c2={2,3,6}] (2 cells, {2,3,6}, RCC y=2 with C in b1)
    #    Targets r1c1 & r1c2 (inside pivot C!) see A (r1) and B (b1) on z=3 -> eliminated!
    vals_p, cands_p = _blank_board(ALL)
    cands_p[_rc(0, 0)] = _mask(1, 3, 4)
    cands_p[_rc(0, 1)] = _mask(2, 3, 4)
    cands_p[_rc(0, 2)] = _mask(1, 2, 4)
    cands_p[_rc(0, 4)] = _mask(1, 3, 5)
    cands_p[_rc(0, 5)] = _mask(1, 3, 5)
    cands_p[_rc(1, 0)] = _mask(2, 3, 6)
    cands_p[_rc(1, 1)] = _mask(2, 3, 6)
    bp = Board.from_candidates(vals_p, cands_p)
    step_p = find_als_xy_wing(bp, build_aux_views(bp))
    assert step_p is not None
    assert step_p.tech == Tech.ALS_XY_WING
    assert (_rc(0, 0), 3) in step_p.eliminations
    assert (_rc(0, 1), 3) in step_p.eliminations

    # 3. Negative: A and B share ONLY the same single RCC x==y==1 with C -> None
    vals_n, cands_n = _blank_board(_mask(4, 5, 6, 7, 8, 9))
    cands_n[_rc(0, 0)] = _mask(1, 4)  # C
    cands_n[_rc(0, 4)] = _mask(1, 3)  # A: RCC={1} with C
    cands_n[_rc(3, 0)] = _mask(1, 3)  # B: RCC={1} with C (same single RCC!)
    cands_n[_rc(3, 4)] = _mask(3, 4, 5, 6, 7, 8)
    bn = Board.from_candidates(vals_n, cands_n)
    assert find_als_xy_wing(bn, build_aux_views(bn)) is None

    # 4. Negative: z equals the only RCC (A={1,5}, B={1,2}, C={1,2}, target has 1 -> rx=0)
    vals_n2, cands_n2 = _blank_board(_mask(4, 5, 6, 7, 8, 9))
    cands_n2[_rc(0, 0)] = _mask(1, 2)
    cands_n2[_rc(0, 4)] = _mask(1, 5)
    cands_n2[_rc(3, 0)] = _mask(1, 2)
    cands_n2[_rc(3, 4)] = _mask(1, 4, 5, 6, 7, 8)
    bn2 = Board.from_candidates(vals_n2, cands_n2)
    assert find_als_xy_wing(bn2, build_aux_views(bn2)) is None


def test_grouped_x_chain_positive_overlap_dedup_tiebreak_and_self_confirm() -> None:
    import scorer as scorer_mod
    from defs import ScorerConfig, Step
    from sdkb_io import parse_grid_str

    # 1. Single-to-group len=3 Grouped X-Chain on d=5 where plain find_x_chain returns None:
    #    r1 = {r1c1, r1c5, r1c6} -> strong r1c1 = [r1c5/r1c6]
    #    b2 = {r1c5, r1c6, r2c4, r3c4, r3c6} -> weak [r1c5/r1c6] - [r2c4/r3c4]
    #    c4 = {r2c4, r3c4, r7c4} -> strong [r2c4/r3c4] = r7c4
    #    Target: r7c1 sees both r1c1 (c1) and r7c4 (r7) -> r7c1 != 5!
    #    Add neutral cells so no unit has count == 2 (plain X-Chain impossible).
    cells_len3 = [
        _rc(0, 0), _rc(0, 4), _rc(0, 5),              # r1 = 3
        _rc(1, 3), _rc(2, 3), _rc(2, 5),              # b2 = 5
        _rc(6, 3), _rc(6, 0),                         # c4 = 3, target r7c1
        # Break any count==2 units cleanly without touching r1 or c4:
        _rc(1, 0), _rc(1, 1),                         # r2=3, b1=3, c1=3
        _rc(2, 1), _rc(2, 8), _rc(3, 1),              # c2=3, r3=4 (no grouped strong link in r3)
        _rc(3, 4), _rc(4, 4),                         # c5=3
        _rc(4, 5),                                    # c6=3
        _rc(6, 8), _rc(7, 8), _rc(8, 8),              # r7=3, c9=3, b9=3
        _rc(7, 1), _rc(8, 1),                         # b7=3
        _rc(7, 4), _rc(8, 5),                         # b8=3
        _rc(3, 2), _rc(4, 2), _rc(5, 2),              # b4=4, r4=3, r5=3
    ]
    b_g3 = _single_digit_board(5, cells_len3)
    assert find_x_chain(b_g3, build_aux_views(b_g3)) is None
    step3 = find_grouped_x_chain(b_g3, build_aux_views(b_g3))
    assert step3 is not None
    assert step3.tech == Tech.X_CHAIN
    assert step3.tier == 4
    assert "Grouped X-Chain" in step3.detail
    assert "[len=3]" in step3.detail
    assert (_rc(6, 0), 5) in step3.eliminations

    # 2. Negative: remove target r7c1 and verify no grouped elimination remains
    #    (keep neutral cells in a clean board with no grouped strong links)
    b_neg = _single_digit_board(
        5,
        [
            _rc(0, 0), _rc(0, 4), _rc(0, 8),
            _rc(4, 0), _rc(4, 4), _rc(4, 8),
            _rc(8, 0), _rc(8, 4), _rc(8, 8),
        ],
    )
    assert find_grouped_x_chain(b_neg, build_aux_views(b_neg)) is None

    # 3. Overlapping group endpoints (s=[r8c4/r8c5], t=[r8c5/r9c5], sharing r8c5):
    #    r8: [r8c4/r8c5] = r8c7 (strong)
    #    c7: r8c7 - r3c7 (weak; extra r5c7 breaks c7 strong)
    #    b3: r3c7 = r1c8 (strong)
    #    r1: r1c8 - r1c5 (weak; extra r1c1 breaks r1 strong)
    #    c5: r1c5 = [r8c5/r9c5] (strong)
    #    Target: r9c4 (in b8, sees both [r8c4/r8c5] and [r8c5/r9c5]) -> r9c4 != 2!
    cells_ov = [
        _rc(7, 3), _rc(7, 4), _rc(7, 6),              # r8 = 3 -> [r8c4/r8c5] = r8c7
        _rc(2, 6), _rc(4, 6),                         # c7 = 3 -> r8c7 - r3c7
        _rc(0, 7),                                    # b3 = 2 -> r3c7 = r1c8
        _rc(0, 4), _rc(0, 0),                         # r1 = 3 -> r1c8 - r1c5
        _rc(8, 4),                                    # c5 = 3 -> r1c5 = [r8c5/r9c5]
        _rc(8, 3),                                    # target r9c4 in b8!
        # Break incidental strong links in other units without touching r8, b3, c5:
        _rc(2, 0), _rc(2, 1), _rc(1, 2),              # r3=3, b1=4 (no partition), c3=3
        _rc(4, 0), _rc(4, 1),                         # r5=3, c1=3, b4=2->add (5,1)
        _rc(5, 1), _rc(5, 7), _rc(5, 8),              # c2=3, b4=3, r6=3
        _rc(4, 7),                                    # c8=3, b6=3
        _rc(8, 0), _rc(8, 8),                         # r9=4 (no grouped strong link in r9)
        _rc(3, 3), _rc(5, 3),                         # c4=4, b5=2->add (3,5)
        _rc(3, 5), _rc(3, 2),                         # r4=3, b5=3
        _rc(6, 7), _rc(6, 8), _rc(6, 2),              # r7=3, b9=3
    ]
    b_ov = _single_digit_board(2, cells_ov)
    step_ov = find_grouped_x_chain(b_ov, build_aux_views(b_ov))
    assert step_ov is not None
    assert step_ov.tech == Tech.X_CHAIN
    assert "Grouped X-Chain" in step_ov.detail
    assert "[len=5]" in step_ov.detail
    assert (_rc(8, 3), 2) in step_ov.eliminations

    # 4. strong_adj deduplication & ascending sort when a line and box coincide:
    #    r1 and b1 both have ONLY {r1c1, r1c2, r1c3} for d=7 -> strong link discovered twice!
    b_dup = _single_digit_board(7, [_rc(0, 0), _rc(0, 1), _rc(0, 2)])
    aux_dup = build_aux_views(b_dup)
    nodes_d, _, _, strong_d, weak_d = _build_grouped_digit_graph(
        b_dup, 7, aux_dup.graph().cand_cells_mask[7]
    )
    for adj in strong_d:
        assert len(adj) == len(set(adj)), "strong_adj must be deduplicated"
        assert list(adj) == sorted(adj), "strong_adj must be strictly ascending"
    for adj in weak_d:
        assert len(adj) == len(set(adj)), "weak_adj must be deduplicated"
        assert list(adj) == sorted(adj), "weak_adj must be strictly ascending"
    # Node 0 is (r1c1,) and group (r1c2, r1c3) is not formed (all 3 cells form 1 group),
    # verify strong link count between (r1c1,) and no duplicates exist across all nodes.
    assert (_rc(0, 0), _rc(0, 1), _rc(0, 2)) in nodes_d

    # 2-cell coincidence: r1 and b1 both have ONLY {r1c1, r1c2} -> strong link (0, 1) found twice
    b_dup2 = _single_digit_board(7, [_rc(0, 0), _rc(0, 1)])
    aux_dup2 = build_aux_views(b_dup2)
    _, _, _, strong_d2, _ = _build_grouped_digit_graph(
        b_dup2, 7, aux_dup2.graph().cand_cells_mask[7]
    )
    assert strong_d2[0] == (1,)
    assert strong_d2[1] == (0,)

    # 5. Global shortest-odd-depth tie-break across digits + best_depth==1 early break:
    #    Combine d=1 len=5 chain (from cells_ov) + d=5 len=3 chain (from cells_len3)
    vals_tb, cands_tb = _blank_board(_mask(8, 9))
    for c in cells_ov:
        cands_tb[c] |= BIT[1]
    for c in cells_len3:
        cands_tb[c] |= BIT[5]
    b_tb = Board.from_candidates(vals_tb, cands_tb)
    step_tb = find_grouped_x_chain(b_tb, build_aux_views(b_tb))
    assert step_tb is not None
    assert "d=5" in step_tb.detail
    assert "[len=3]" in step_tb.detail

    # Add a depth-1 Pointing/Box-Line link on d=2 (r1={r1c1,r1c2} eliminating r2c1!=2) ->
    # triggers best_depth == 1 early exit across remaining digits 3..9
    cands_tb1 = list(cands_tb)
    cands_tb1[_rc(0, 0)] |= BIT[2]
    cands_tb1[_rc(0, 1)] |= BIT[2]
    cands_tb1[_rc(1, 0)] |= BIT[2]
    cands_tb1[_rc(3, 0)] |= BIT[2]  # break c1 strong link so r1c1=r1c2 eliminates r2c1!=2
    b_tb1 = Board.from_candidates(vals_tb, cands_tb1)
    step_tb1 = find_grouped_x_chain(b_tb1, build_aux_views(b_tb1))
    assert step_tb1 is not None
    assert "d=2" in step_tb1.detail
    assert "[len=1]" in step_tb1.detail
    assert (_rc(1, 0), 2) in step_tb1.eliminations

    # 6. Both t == s self-confirmation branches (single-cell placement & group elimination)
    #    plus scorer.py slow-path Tier 4 placement handling:
    #    Construct a grouped digit graph with a single-cell self-confirming odd cycle
    #    traversing a group node: r1c1 = [r1c5/r1c6] - r2c4 = r5c4 - r5c1 = r1c1 (len=5)
    #    and a group-node self-confirming cycle on [r1c5/r1c6] (len=5) eliminating r2c5!=5.
    b_sc = _single_digit_board(
        5,
        [
            _rc(0, 0), _rc(0, 4), _rc(0, 5),  # r1: r1c1 = [r1c5/r1c6]
            _rc(1, 3), _rc(1, 4),             # b2: r2c4 weak to [r1c5/r1c6], r2c5 sees [r1c5/r1c6]
            _rc(1, 7), _rc(7, 4),             # break r2 and c5 pointing pairs inside b2
            _rc(4, 3),                        # c4: r2c4 = r5c4
            _rc(4, 0),                        # r5: r5c4 - r5c1; c1: r5c1 = r1c1
        ],
    )
    aux_sc = build_aux_views(b_sc)
    cand_m5 = aux_sc.graph().cand_cells_mask[5]
    nodes_sc, nmask_sc, npeers_sc, _, _ = _build_grouped_digit_graph(b_sc, 5, cand_m5)
    idx_single = nodes_sc.index((_rc(0, 0),))
    idx_group = nodes_sc.index((_rc(0, 4), _rc(0, 5)))

    # 6a. Single-cell t == s branch (len(nodes[s]) == 1 -> placements) traversing a group node
    step_single_sc = _grouped_x_chain_endpoint_step(
        5,
        cand_m5,
        nodes_sc,
        nmask_sc,
        npeers_sc,
        idx_single,
        idx_single,
        5,
        lambda: "r1c1 = [r1c5/r1c6] - r2c4 = r5c4 - r5c1 = r1c1",
    )
    assert step_single_sc is not None
    assert step_single_sc.tech == Tech.X_CHAIN
    assert step_single_sc.tier == 4
    assert step_single_sc.placements == ((_rc(0, 0), 5),)
    assert step_single_sc.eliminations == ()
    assert "self-confirm r1c1=5" in step_single_sc.detail
    assert "[r1c5/r1c6]" in step_single_sc.detail

    # 6b. Group-node t == s branch (len(nodes[s]) >= 2 -> eliminations from node_peers[s])
    step_group_sc = _grouped_x_chain_endpoint_step(
        5,
        cand_m5,
        nodes_sc,
        nmask_sc,
        npeers_sc,
        idx_group,
        idx_group,
        5,
        lambda: "[r1c5/r1c6] - r2c4 = r5c4 - r5c1 = r1c1 = [r1c5/r1c6]",
    )
    assert step_group_sc is not None
    assert step_group_sc.tech == Tech.X_CHAIN
    assert step_group_sc.tier == 4
    assert step_group_sc.placements == ()
    assert (_rc(1, 3), 5) in step_group_sc.eliminations
    assert (_rc(1, 4), 5) in step_group_sc.eliminations
    assert "self-confirm [r1c5/r1c6]" in step_group_sc.detail

    # 6c. Shortest-odd-depth dominance on b_sc: len=3 open chain r1c1=r5c1-r5c4=r2c4
    #     eliminating [r1c5/r1c6] strictly beats the len=5 self-confirming cycle.
    step_sc_dom = find_grouped_x_chain(b_sc, aux_sc)
    assert step_sc_dom is not None
    assert "[len=3]" in step_sc_dom.detail
    assert (_rc(0, 4), 5) in step_sc_dom.eliminations
    assert (_rc(0, 5), 5) in step_sc_dom.eliminations

    # 6d. Verify scorer.py slow-path Tier 4 placement handling end-to-end with oracle ON
    #     (places a true solution digit in a Tier 4 step, updates stalls[4], base_tier=4,
    #     elim_steps, and passes _oracle_check + final solution check).
    puzzle_37551 = parse_grid_str(
        "050300409000007050400065021500000900097000130006000005960570003030400000705009040"
    )
    from board import solve_unique

    sol_37551 = solve_unique(puzzle_37551)
    assert sol_37551 is not None
    emitted_once = False
    orig_t4_dets = scorer_mod.tier4_detectors

    def _patched_t4_dets(cfg: ScorerConfig):
        real_dets = orig_t4_dets(cfg)

        def _inject_single_sc(b: Board, aux) -> Step | None:
            nonlocal emitted_once
            if not emitted_once:
                emitted_once = True
                # Pick first empty cell and emit a Tier 4 self-confirm placement step
                for c in range(81):
                    if b.values[c] == 0:
                        d_true = sol_37551[c]
                        return Step(
                            tech=Tech.X_CHAIN,
                            tier=4,
                            placements=((c, d_true),),
                            detail=f"Grouped X-Chain d={d_true} self-confirm {c}={d_true} [len=5]",
                        )
            return None

        return (_inject_single_sc,) + real_dets

    scorer_mod.tier4_detectors = _patched_t4_dets
    try:
        res_sc = scorer_mod.score_puzzle(
            puzzle_37551,
            config=ScorerConfig(debug_verify_with_oracle=True, record_trace=True),
            solution=sol_37551,
        )
    finally:
        scorer_mod.tier4_detectors = orig_t4_dets

    assert emitted_once is True
    assert res_sc.solved is True
    assert res_sc.base_tier == 4
    assert res_sc.stalls[4] >= 1
    assert res_sc.technique_mask & (1 << Tech.X_CHAIN)
    assert any(
        st.tier == 4 and len(st.placements) == 1 and "self-confirm" in st.detail
        for st in (res_sc.trace or ())
    )


def test_wxyz_wing_positive_negative_and_quad_exclusion() -> None:
    # Filler {5,6,7,8,9} has popcount 5 so filler cells can never act as pivot or wing (2..4).
    vals, cands = _blank_board(_mask(5, 6, 7, 8, 9))
    # Pivot r1c1={1,2,3,4}, wings r1c2={1,2}, r2c1={1,3}, r1c5={1,4}:
    #   2 in {r1c1,r1c2} (peers), 3 in {r1c1,r2c1} (peers), 4 in {r1c1,r1c5} (peers),
    #   1 in {r1c1,r1c2,r2c1,r1c5} (non-restricted: r2c1 and r1c5 do not see each other).
    cands[_rc(0, 0)] = _mask(1, 2, 3, 4)
    cands[_rc(0, 1)] = _mask(1, 2)
    cands[_rc(1, 0)] = _mask(1, 3)
    cands[_rc(0, 4)] = _mask(1, 4)

    # 1. Negative: no target cell seeing all 4 z=1 cells
    assert find_wxyz_wing(Board.from_candidates(vals, cands)) is None

    # 2. Positive: target r1c3 (in r1 & b1) sees all 4 cells holding z=1 -> r1c3 != 1
    cands[_rc(0, 2)] = _mask(1, 5, 6, 7, 8)
    step = find_wxyz_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.XYZ_WING
    assert step.tier == 3
    assert "WXYZ-Wing z=1" in step.detail
    assert step.eliminations == ((_rc(0, 2), 1),)

    # 3. Negative (2 non-restricted digits): add 4 to r2c1 -> both 1 and 4 are non-restricted
    cands_2nr = list(cands)
    cands_2nr[_rc(1, 0)] = _mask(1, 3, 4)
    assert find_wxyz_wing(Board.from_candidates(vals, cands_2nr)) is None

    # 4. Naked Quad exclusion (0 non-restricted digits): all 4 cells in box 1 -> must NOT fire
    vals_nq, cands_nq = _blank_board(_mask(5, 6, 7, 8, 9))
    cands_nq[_rc(0, 0)] = _mask(1, 2, 3, 4)
    cands_nq[_rc(0, 1)] = _mask(1, 2)
    cands_nq[_rc(1, 0)] = _mask(1, 3)
    cands_nq[_rc(0, 2)] = _mask(1, 4)
    cands_nq[_rc(1, 1)] = _mask(1, 5, 6, 7, 8)  # target in box 1
    assert find_wxyz_wing(Board.from_candidates(vals_nq, cands_nq)) is None


def test_ur_extended_type5_type6_hidden_ur_and_ul6() -> None:
    from defs import ScorerConfig
    from techniques.tier3 import tier3_detectors

    # 1. UR Type 5 (diagonal 2-roof): rect (r1c1,r1c2,r4c1,r4c2), floors r1c2,r4c1={1,2},
    #    roofs r1c1,r4c2={1,2,3}; targets r2c2 (b1 & c2) and r5c1 (b4 & c1) carry 3.
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2, 3)
    cands[_rc(0, 1)] = _mask(1, 2)
    cands[_rc(3, 0)] = _mask(1, 2)
    cands[_rc(3, 1)] = _mask(1, 2, 3)
    # Break Type 6 / Hidden UR strong links on r1, r4, c1, c2
    cands[_rc(0, 8)] = _mask(1, 2, 6, 7, 8)
    cands[_rc(3, 8)] = _mask(1, 2, 6, 7, 8)
    cands[_rc(8, 0)] = _mask(1, 2, 6, 7, 8)
    cands[_rc(8, 1)] = _mask(1, 2, 6, 7, 8)
    cands[_rc(1, 1)] = _mask(3, 6, 7, 8)
    cands[_rc(4, 0)] = _mask(3, 6, 7, 8)
    step5d = find_unique_rectangle(Board.from_candidates(vals, cands))
    assert step5d is not None
    assert step5d.tech == Tech.UNIQUE_RECTANGLE
    assert "UR Type 5" in step5d.detail
    assert step5d.eliminations == ((_rc(1, 1), 3), (_rc(4, 0), 3))

    # 2. UR Type 5 (3-roof): add extra 3 to r1c2 -> only r2c2 sees all 3 roofs
    cands5t = list(cands)
    cands5t[_rc(0, 1)] = _mask(1, 2, 3)
    step5t = find_unique_rectangle(Board.from_candidates(vals, cands5t))
    assert step5t is not None
    assert "UR Type 5" in step5t.detail
    assert step5t.eliminations == ((_rc(1, 1), 3),)

    # 3. UR Type 6: canonical order (d_strong in (1,2) -> parallel rows before parallel cols)
    vals6, cands6 = _blank_board(_mask(6, 7, 8, 9))
    cands6[_rc(0, 0)] = _mask(1, 2)       # diagonal floor
    cands6[_rc(3, 1)] = _mask(1, 2)       # diagonal floor
    cands6[_rc(0, 1)] = _mask(1, 2, 3)    # diagonal roof
    cands6[_rc(3, 0)] = _mask(1, 2, 4)    # diagonal roof (distinct extra -> no Type 5)
    # Digit 1 strong in r1 & r4; digit 2 strong in c1 & c2 -> rows (r1,r4) on d=1 must fire first
    cands6[_rc(8, 0)] = _mask(1, 6, 7, 8)
    cands6[_rc(8, 1)] = _mask(1, 6, 7, 8)
    cands6[_rc(0, 8)] = _mask(2, 6, 7, 8)
    cands6[_rc(3, 8)] = _mask(2, 6, 7, 8)
    step6r = find_unique_rectangle(Board.from_candidates(vals6, cands6))
    assert step6r is not None
    assert "UR Type 6" in step6r.detail
    assert "strong 1 in r1,r4" in step6r.detail
    assert step6r.eliminations == ((_rc(0, 1), 1), (_rc(3, 0), 1))

    # Break row strong link on d=1 -> parallel cols (c1,c2) on d=2 fires
    cands6c = list(cands6)
    cands6c[_rc(0, 8)] = _mask(1, 2, 6, 7, 8)
    step6c = find_unique_rectangle(Board.from_candidates(vals6, cands6c))
    assert step6c is not None
    assert "UR Type 6" in step6c.detail
    assert "strong 2 in c1,c2" in step6c.detail
    assert step6c.eliminations == ((_rc(0, 1), 2), (_rc(3, 0), 2))

    # 4. Hidden UR (standard 3-roof + bivalue opp diagonal-floor orthogonal-strong-link case)
    vals_h, cands_h = _blank_board(_mask(6, 7, 8, 9))
    cands_h[_rc(0, 0)] = _mask(1, 2)       # floor
    cands_h[_rc(0, 1)] = _mask(1, 2, 3)    # adj_c of r4c2
    cands_h[_rc(3, 0)] = _mask(1, 2, 4)    # adj_r of r4c2
    cands_h[_rc(3, 1)] = _mask(1, 2, 5)    # opp (3-roof)
    # Digit 1 confined to {r4c2,r4c1} in r4 and {r4c2,r1c2} in c2; break r1, c1
    cands_h[_rc(0, 8)] = _mask(1, 2, 6, 7, 8)
    cands_h[_rc(8, 0)] = _mask(1, 2, 6, 7, 8)
    cands_h[_rc(3, 8)] = _mask(2, 6, 7, 8)
    cands_h[_rc(8, 1)] = _mask(2, 6, 7, 8)
    step_h = find_unique_rectangle(Board.from_candidates(vals_h, cands_h))
    assert step_h is not None
    assert "Hidden UR" in step_h.detail
    assert step_h.eliminations == ((_rc(3, 1), 2),)

    # Bivalue opp case (no cands[opp] != pair_mask guard): opp r4c2={1,2}, UR Type 6 does NOT apply
    cands_hb = list(cands_h)
    cands_hb[_rc(3, 1)] = _mask(1, 2)
    step_hb = find_unique_rectangle(Board.from_candidates(vals_h, cands_hb))
    assert step_hb is not None
    assert "Hidden UR" in step_hb.detail
    assert step_hb.eliminations == ((_rc(3, 1), 2),)

    # 5. 6-Cell Unique Loop (Types 1, 2 non-peering, 3, 4)
    #    Valid 3-box 6-loop: r1c1 - r1c4 - r4c4 - r4c5 - r2c5 - r2c1 (every unit <= 1 per color)
    loop6 = [_rc(0, 0), _rc(0, 3), _rc(3, 3), _rc(3, 4), _rc(1, 4), _rc(1, 0)]

    # 5a. UL-6 Type 1 (1 roof at r4c5)
    vals_u, cands_u = _blank_board(_mask(6, 7, 8, 9))
    for c in loop6:
        cands_u[c] = _mask(1, 2)
    cands_u[_rc(3, 4)] = _mask(1, 2, 3)
    step_u1 = find_unique_rectangle(Board.from_candidates(vals_u, cands_u))
    assert step_u1 is not None
    assert "Unique Loop (6) Type 1" in step_u1.detail
    assert step_u1.eliminations == ((_rc(3, 4), 1), (_rc(3, 4), 2))

    # 5b. UL-6 Type 2 (non-peering roofs r1c1 and r4c5 sharing extra 3)
    cands_u2 = list(cands_u)
    cands_u2[_rc(0, 0)] = _mask(1, 2, 3)
    cands_u2[_rc(0, 4)] = _mask(3, 6, 7, 8)  # sees r1c1 (r1) and r4c5 (c5)
    cands_u2[_rc(3, 0)] = _mask(3, 6, 7, 8)  # sees r1c1 (c1) and r4c5 (r4)
    step_u2 = find_unique_rectangle(Board.from_candidates(vals_u, cands_u2))
    assert step_u2 is not None
    assert "Unique Loop (6) Type 2" in step_u2.detail
    assert step_u2.eliminations == ((_rc(0, 4), 3), (_rc(3, 0), 3))

    # 5c. UL-6 Type 3 (peering roofs r1c1={1,2,3}, r1c4={1,2,4}, partner r1c7={3,4}, target r1c9)
    vals_u3, cands_u3 = _blank_board(_mask(6, 7, 8, 9))
    for c in loop6:
        cands_u3[c] = _mask(1, 2)
    cands_u3[_rc(0, 0)] = _mask(1, 2, 3)
    cands_u3[_rc(0, 3)] = _mask(1, 2, 4)
    cands_u3[_rc(0, 6)] = _mask(3, 4)
    cands_u3[_rc(0, 7)] = _mask(1, 2, 6, 7, 8)  # break UL-6 Type 4 in r1
    cands_u3[_rc(0, 8)] = _mask(3, 4, 6, 7, 8)  # target in r1
    step_u3 = find_unique_rectangle(Board.from_candidates(vals_u3, cands_u3))
    assert step_u3 is not None
    assert "Unique Loop (6) Type 3" in step_u3.detail
    assert step_u3.eliminations == ((_rc(0, 8), 3), (_rc(0, 8), 4))

    # 5d. UL-6 Type 4 (peering roofs r1c1, r1c4 with digit 1 confined to them in r1)
    cands_u4 = list(cands_u3)
    cands_u4[_rc(0, 6)] = _mask(6, 7, 8, 9)  # remove Type 3 partner
    cands_u4[_rc(0, 7)] = _mask(2, 6, 7, 8)  # digit 1 strong in r1 on {r1c1,r1c4}
    step_u4 = find_unique_rectangle(Board.from_candidates(vals_u3, cands_u4))
    assert step_u4 is not None
    assert "Unique Loop (6) Type 4" in step_u4.detail
    assert step_u4.eliminations == ((_rc(0, 0), 2), (_rc(0, 3), 2))

    # 5e. Negative (4 cells in one box: count_even[b1] == count_odd[b1] == 2 > 1 -> rejected!)
    vals_4b, cands_4b = _blank_board(_mask(6, 7, 8, 9))
    for c in (_rc(0, 0), _rc(0, 1), _rc(1, 1), _rc(1, 3), _rc(2, 3), _rc(2, 0)):
        cands_4b[c] = _mask(1, 2)
    cands_4b[_rc(2, 3)] = _mask(1, 2, 3)  # would trigger Type 1 if 4-in-one-box were accepted
    assert find_unique_rectangle(Board.from_candidates(vals_4b, cands_4b)) is None

    # 5f. Negative (unbalanced box color counts -> rejected!)
    vals_unb, cands_unb = _blank_board(_mask(6, 7, 8, 9))
    for c in (_rc(0, 0), _rc(0, 3), _rc(3, 3), _rc(3, 6), _rc(1, 6), _rc(1, 0)):
        cands_unb[c] = _mask(1, 2)
    cands_unb[_rc(3, 6)] = _mask(1, 2, 3)
    assert find_unique_rectangle(Board.from_candidates(vals_unb, cands_unb)) is None

    # 5g. --no-uniqueness gate excludes find_unique_rectangle cleanly
    assert find_unique_rectangle not in tier3_detectors(ScorerConfig(allow_uniqueness=False))


def test_continuous_nice_loop_x_xy_aic_and_grouped() -> None:
    # 1. X-Chain Continuous Loop (4-node ring on d=5):
    #    r1c1 = r1c5 - r4c5 = r4c1 - r1c1 -> eliminates BOTH r7c1!=5 and r8c5!=5 in one step
    vals_x, cands_x = _blank_board(_mask(8, 9))
    for c in (_rc(0, 0), _rc(0, 4), _rc(3, 4), _rc(3, 0), _rc(6, 0), _rc(7, 4)):
        cands_x[c] |= BIT[5]
    bx = Board.from_candidates(vals_x, cands_x)
    step_x = find_x_chain(bx, build_aux_views(bx))
    assert step_x is not None
    assert step_x.tech == Tech.X_CHAIN
    assert "Continuous Loop [len=4]" in step_x.detail
    assert step_x.eliminations == ((_rc(6, 0), 5), (_rc(7, 4), 5))

    # 2. XY-Chain Continuous Loop (8-node XY-Ring with non-bivalue targets on all 4 weak links):
    #    r1c1={1,2}, r1c5={2,3}, r4c5={3,4}, r4c1={4,1}
    vals_xy, cands_xy = _blank_board(_mask(7, 8, 9))
    cands_xy[_rc(0, 0)] = _mask(1, 2)
    cands_xy[_rc(0, 4)] = _mask(2, 3)
    cands_xy[_rc(3, 4)] = _mask(3, 4)
    cands_xy[_rc(3, 0)] = _mask(4, 1)
    # Non-bivalue targets seeing each weak link
    cands_xy[_rc(0, 7)] = _mask(2, 7, 8, 9)
    cands_xy[_rc(7, 4)] = _mask(3, 7, 8, 9)
    cands_xy[_rc(3, 7)] = _mask(4, 7, 8, 9)
    cands_xy[_rc(7, 0)] = _mask(1, 7, 8, 9)
    bxy = Board.from_candidates(vals_xy, cands_xy)
    step_xy = find_xy_chain(bxy, build_aux_views(bxy))
    assert step_xy is not None
    assert step_xy.tech == Tech.XY_CHAIN
    assert "Continuous Loop [len=8]" in step_xy.detail
    assert step_xy.eliminations == (
        (_rc(0, 7), 2),
        (_rc(3, 7), 4),
        (_rc(7, 0), 1),
        (_rc(7, 4), 3),
    )

    # 3. AIC Continuous Nice Loop (peer-cell same-digit + same-cell reduction in one step):
    #    r1c1(1) = r1c5(1) - r1c5(2) = r4c5(2) - r4c1(2) = r4c1(1) - r1c1(1)
    vals_a, cands_a = _blank_board(_mask(7, 8, 9))
    cands_a[_rc(0, 0)] = _mask(1, 8, 9)
    cands_a[_rc(0, 4)] = _mask(1, 2, 7)      # same-cell weak link (1)-(2) -> eliminates 7!
    cands_a[_rc(3, 4)] = _mask(2, 8, 9)
    cands_a[_rc(3, 0)] = _mask(1, 2)         # bivalue strong link
    cands_a[_rc(3, 7)] = _mask(2, 8, 9)      # peer target on weak link r4c5(2)-r4c1(2)
    cands_a[_rc(7, 0)] = _mask(1, 8, 9)      # peer target on weak link r4c1(1)-r1c1(1)
    ba = Board.from_candidates(vals_a, cands_a)
    step_a = find_aic(ba, build_aux_views(ba))
    assert step_a is not None
    assert step_a.tech == Tech.AIC
    assert "Continuous Loop [len=6]" in step_a.detail
    assert step_a.eliminations == (
        (_rc(0, 4), 7),
        (_rc(3, 7), 2),
        (_rc(7, 0), 1),
    )

    # 4. Grouped X-Chain Continuous Loop (4-node grouped ring on d=5):
    #    r1c1 = [r1c4/r1c5] - [r2c4/r2c5] = r2c1 - r1c1
    #    Eliminates BOTH r3c4!=5 (in b2) AND r3c1!=5, r7c1!=5 (in c1/b1) in one step!
    vals_g, cands_g = _blank_board(_mask(8, 9))
    for c in (
        _rc(0, 0), _rc(0, 3), _rc(0, 4),  # r1: r1c1 = [r1c4/r1c5]
        _rc(1, 0), _rc(1, 3), _rc(1, 4),  # r2: r2c1 = [r2c4/r2c5]
        _rc(2, 3),                        # b2 target seeing [r1c4/r1c5] and [r2c4/r2c5]
        _rc(2, 0), _rc(6, 0),             # c1/b1 targets seeing r1c1 and r2c1
        _rc(6, 3), _rc(7, 3),             # break c4 strong links
        _rc(6, 4), _rc(7, 4),             # break c5 strong links
        _rc(2, 8),                        # break r3 strong links (1 cell in b3)
        _rc(6, 7), _rc(6, 8),             # b9 / c8 / c9 / r7
        _rc(7, 7), _rc(7, 8),             # b9 (2x2 -> no strong links)
        _rc(4, 7),                        # break c8 strong link
        _rc(7, 0), _rc(7, 1),             # break r8 and b7 strong links
    ):
        cands_g[c] |= BIT[5]
    bg = Board.from_candidates(vals_g, cands_g)
    step_g = find_grouped_x_chain(bg, build_aux_views(bg))
    assert step_g is not None
    assert step_g.tech == Tech.X_CHAIN
    assert "Grouped X-Chain Continuous Loop d=5 [len=4]" in step_g.detail
    assert (_rc(2, 0), 5) in step_g.eliminations
    assert (_rc(2, 3), 5) in step_g.eliminations
    assert (_rc(6, 0), 5) in step_g.eliminations

    # 5. Non-simple repeated-node cycle rejection:
    #    Build a minimal synthetic LinkGraph where s=n0 -> n1 -> n2 -> n3 -> n7 -> n8 -> n1 -> n4
    #    repeats n1 (once ON at depth 1, once OFF at depth 6) while closing via n4-n0.
    from techniques.tier4 import LinkGraph, NUM_NODES, _find_chain

    n_nodes = NUM_NODES
    s_cell = [() for _ in range(n_nodes)]
    s_unit = [() for _ in range(n_nodes)]
    s_all: list[tuple[int, ...]] = [() for _ in range(n_nodes)]
    w_peer = [() for _ in range(n_nodes)]
    w_biv = [() for _ in range(n_nodes)]
    w_all_sets: list[set[int]] = [set() for _ in range(n_nodes)]

    n0, n1, n2, n3, n4, n5, n6, n7, n8 = (
        _rc(0, 0) * 9,
        _rc(0, 1) * 9,
        _rc(0, 2) * 9,
        _rc(1, 2) * 9,
        _rc(1, 0) * 9,
        _rc(2, 0) * 9,  # target on (n0, n4)
        _rc(0, 3) * 9,  # extra target on (n1, n2) — MUST NOT be emitted since loop is non-simple
        _rc(4, 2) * 9,
        _rc(4, 1) * 9,
    )
    # Strong links: n0=n1, n2=n3, n7=n8, n1=n4
    s_all[n0] = (n1,)
    s_all[n2] = (n3,)
    s_all[n7] = (n8,)
    s_all[n1] = (n4,)
    # Weak links for BFS traversal (omit n4->n0 from BFS weak_all so n1 cannot self-confirm
    # at depth 3; include (n0, n4) in weak_all_set so n0's depth-7 non-simple path directly
    # exercises the len(set(path)) == len(path) guard and falls back to open-chain [len=7]).
    for a_n, b_n in (
        (n1, n2),
        (n3, n7),
        (n8, n1),
        (n0, n5),
        (n4, n5),
        (n1, n6),
        (n2, n6),
    ):
        w_all_sets[a_n].add(b_n)
        w_all_sets[b_n].add(a_n)
    # Populate weak_all_set with closing edge (n0,n4) and targets n5 (for n0,n4) & n6 (for n1,n2)
    # so only the non-simple depth-7 path from n0 to n4 is productive, directly exercising the
    # len(set(path)) == len(path) guard and open-chain fallback.
    w_all_fsets: list[set[int]] = [set() for _ in range(n_nodes)]
    for a_n, b_n in ((n0, n4), (n0, n5), (n4, n5), (n1, n6), (n2, n6)):
        w_all_fsets[a_n].add(b_n)
        w_all_fsets[b_n].add(a_n)

    syn_graph = LinkGraph(
        cand_cells_mask=(0,) * 10,
        is_bivalue_cell=(False,) * 81,
        strong_cell=tuple(s_cell),
        strong_unit=tuple(s_unit),
        strong_all=tuple(s_all),
        weak_peer=tuple(w_peer),
        weak_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_bivalue_peer=tuple(w_biv),
        weak_bivalue_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_all=tuple(tuple(sorted(st)) for st in w_all_sets),
        weak_all_set=tuple(frozenset(st) for st in w_all_fsets),
    )
    # BFS from n0: path [n0, n1, n2, n3, n7, n8, n1, n4] (depth 7) repeats n1 ->
    # Continuous Loop upgrade MUST be rejected, falling back to open chain eliminating ONLY n5!
    step_ns = _find_chain(syn_graph, "aic", max_depth=8)
    assert step_ns is not None
    assert "Continuous Loop" not in step_ns.detail
    assert "[len=7]" in step_ns.detail
    assert step_ns.eliminations == ((_rc(2, 0), 1),)


# ---- Regression tests for audit fixes (Tier 3 & Tier 4) ----


def test_empty_rectangle_same_stack_and_same_band_single_cell_arm() -> None:
    # 1. Row conjugate pair + single-cell row arm in same stack:
    #    Box 0 ER on d=1: r1c2 (single-cell row arm), r2c1 & r3c1 (col arm)
    #    Row 4 conjugate pair: r4c1, r4c2 (outside box 0, COL[p_out] == COL[r1c2])
    #    Target: r7c2 (col 2, box 6) must be eliminated; r1c2 itself must NOT be eliminated.
    vals, cands = _blank_board(_mask(8, 9))
    for c in (_rc(0, 1), _rc(1, 0), _rc(2, 0), _rc(3, 0), _rc(3, 1), _rc(6, 1)):
        cands[c] |= BIT[1]
    step = find_empty_rectangle(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.EMPTY_RECTANGLE
    assert step.eliminations == ((_rc(6, 1), 1),)

    # Negative: adding a second cell on the row arm (r1c3) invalidates same-stack elimination
    cands_two = list(cands)
    cands_two[_rc(0, 2)] |= BIT[1]
    assert find_empty_rectangle(Board.from_candidates(vals, cands_two)) is None

    # 2. Col conjugate pair + single-cell col arm in same band:
    #    Box 0 ER on d=2: r2c1 (single-cell col arm), r1c2 & r1c3 (row arm)
    #    Col 4 conjugate pair: r1c4, r2c4 (outside box 0, ROW[p_out] == ROW[r2c1])
    #    Target: r2c7 (row 2, box 2) must be eliminated.
    vals2, cands2 = _blank_board(_mask(8, 9))
    for c in (_rc(1, 0), _rc(0, 1), _rc(0, 2), _rc(0, 3), _rc(1, 3), _rc(1, 6)):
        cands2[c] |= BIT[2]
    step2 = find_empty_rectangle(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert step2.tech == Tech.EMPTY_RECTANGLE
    assert step2.eliminations == ((_rc(1, 6), 2),)


def test_wxyz_wing_locked_type0_and_excludes_naked_quad() -> None:
    # Locked (Type-0) WXYZ-Wing: 4 bent cells, 4 digits, 0 non-restricted digits
    vals, cands = _blank_board(_mask(6, 7, 8, 9))
    cands[_rc(0, 0)] = _mask(1, 2, 3, 4)  # pivot
    cands[_rc(0, 1)] = _mask(1, 2, 3, 4)  # w1 (row 0, box 0)
    cands[_rc(0, 4)] = _mask(1, 2)        # w2 (row 0)
    cands[_rc(1, 0)] = _mask(3, 4)        # w3 (box 0)
    # External targets: r1c8 has 1 (row 0), r2c2 has 3 (box 0)
    cands[_rc(0, 7)] = _mask(1, 6, 7)
    cands[_rc(1, 1)] = _mask(3, 6, 7)

    step = find_wxyz_wing(Board.from_candidates(vals, cands))
    assert step is not None
    assert step.tech == Tech.XYZ_WING
    assert "Locked WXYZ-Wing" in step.detail
    assert step.eliminations == ((_rc(0, 7), 1), (_rc(1, 1), 3))

    # Single-unit Naked Quad (all 4 cells in row 0) must still be excluded by find_wxyz_wing
    vals_nq, cands_nq = _blank_board(_mask(6, 7, 8, 9))
    cands_nq[_rc(0, 0)] = _mask(1, 2)
    cands_nq[_rc(0, 1)] = _mask(2, 3)
    cands_nq[_rc(0, 2)] = _mask(3, 4)
    cands_nq[_rc(0, 3)] = _mask(1, 4)
    cands_nq[_rc(0, 5)] = _mask(1, 6, 7)
    assert find_wxyz_wing(Board.from_candidates(vals_nq, cands_nq)) is None


def test_unique_rectangle_and_ul6_missing_candidate_roofs() -> None:
    # 1. Missing-candidate UR Type 1: 3 floors {1,2}, roof {1,7} (2 already eliminated)
    vals1, cands1 = _blank_board(_mask(4, 5, 6))
    cands1[_rc(0, 0)] = _mask(1, 2)
    cands1[_rc(0, 1)] = _mask(1, 2)
    cands1[_rc(3, 0)] = _mask(1, 2)
    cands1[_rc(3, 1)] = _mask(1, 7)
    step1 = find_unique_rectangle(Board.from_candidates(vals1, cands1))
    assert step1 is not None
    assert "UR Type 1" in step1.detail
    assert step1.eliminations == ((_rc(3, 1), 1),)

    # Soundness guard: if digit 2 is actually PLACED in box 3 (r5c3=2), UR MUST NOT fire!
    vals1_blk = list(vals1)
    cands1_blk = list(cands1)
    vals1_blk[_rc(4, 2)] = 2
    cands1_blk[_rc(4, 2)] = BIT[2]
    assert find_unique_rectangle(Board.from_candidates(vals1_blk, cands1_blk)) is None

    # 2. Missing-candidate UR Type 2: floors {1,2}, roofs {1,7} & {2,7} -> elim 7
    vals2, cands2 = _blank_board(_mask(4, 5, 6))
    cands2[_rc(0, 0)] = _mask(1, 2)
    cands2[_rc(0, 1)] = _mask(1, 2)
    cands2[_rc(3, 0)] = _mask(1, 7)
    cands2[_rc(3, 1)] = _mask(2, 7)
    cands2[_rc(3, 5)] = _mask(4, 5, 7)
    step2 = find_unique_rectangle(Board.from_candidates(vals2, cands2))
    assert step2 is not None
    assert "UR Type 2" in step2.detail
    assert step2.eliminations == ((_rc(3, 5), 7),)

    # 3. Missing-candidate UR Type 4: floors {1,2}, roofs {1,7} & {1,2,8}, strong 1 in r4 -> elim r4c2!=2
    vals4, cands4 = _blank_board(_mask(4, 5, 6))
    cands4[_rc(0, 0)] = _mask(1, 2)
    cands4[_rc(0, 1)] = _mask(1, 2)
    cands4[_rc(3, 0)] = _mask(1, 7)
    cands4[_rc(3, 1)] = _mask(1, 2, 8)
    step4 = find_unique_rectangle(Board.from_candidates(vals4, cands4))
    assert step4 is not None
    assert "UR Type 4" in step4.detail
    assert step4.eliminations == ((_rc(3, 1), 2),)

    # 4. Missing-candidate Hidden UR: floor r1c1={1,2}, adj_r r4c1={1,7} (missing 2),
    #    adj_c r1c2={1,8}, opp r4c2={1,2,9}, strong 1 in r4 & c2 -> elim r4c2!=2
    valsh, candsh = _blank_board(_mask(4, 5, 6))
    candsh[_rc(0, 0)] = _mask(1, 2)
    candsh[_rc(0, 1)] = _mask(1, 8)
    candsh[_rc(3, 0)] = _mask(1, 7)
    candsh[_rc(3, 1)] = _mask(1, 2, 9)
    steph = find_unique_rectangle(Board.from_candidates(valsh, candsh))
    assert steph is not None
    assert "Hidden UR" in steph.detail
    assert steph.eliminations == ((_rc(3, 1), 2),)

    # 5. Missing-candidate 6-Cell Unique Loop Type 1:
    #    Loop: r1c1(0,0) - r1c4(0,3) - r2c4(1,3) - r2c7(1,6) - r3c7(2,6) - r3c1(2,0)
    #    5 floors {1,2}, 1 roof r3c1={1,7} (missing 2) -> elim r3c1!=1
    vals6, cands6 = _blank_board(_mask(4, 5, 6))
    for c in (_rc(0, 0), _rc(0, 3), _rc(1, 3), _rc(1, 6), _rc(2, 6)):
        cands6[c] = _mask(1, 2)
    cands6[_rc(2, 0)] = _mask(1, 7)
    step6 = find_unique_rectangle(Board.from_candidates(vals6, cands6))
    assert step6 is not None
    assert "Unique Loop (6) Type 1" in step6.detail
    assert step6.eliminations == ((_rc(2, 0), 1),)


def test_grouped_x_chain_5cell_er_cross() -> None:
    # 1. 5-cell ER cross in Box 0 (r1c1, r1c2, r1c3, r2c1, r3c1):
    #    Graph must create 2-cell non-corner arm nodes (r1c2,r1c3) and (r2c1,r3c1)
    #    with strong links to the full perpendicular 3-cell arms.
    vals, cands = _blank_board(_mask(8, 9))
    for c in (_rc(0, 0), _rc(0, 1), _rc(0, 2), _rc(1, 0), _rc(2, 0)):
        cands[c] |= BIT[1]
    b = Board.from_candidates(vals, cands)
    aux = build_aux_views(b)
    nodes, _, _, strong_adj, _ = _build_grouped_digit_graph(
        b, 1, aux.graph().cand_cells_mask[1]
    )
    assert (_rc(0, 1), _rc(0, 2)) in nodes
    assert (_rc(1, 0), _rc(2, 0)) in nodes
    i_row_full = nodes.index((_rc(0, 0), _rc(0, 1), _rc(0, 2)))
    i_col_full = nodes.index((_rc(0, 0), _rc(1, 0), _rc(2, 0)))
    i_row_arm = nodes.index((_rc(0, 1), _rc(0, 2)))
    i_col_arm = nodes.index((_rc(1, 0), _rc(2, 0)))
    assert i_col_arm in strong_adj[i_row_full]
    assert i_row_arm in strong_adj[i_col_full]

    # 2. Full Grouped X-Chain traversing a 5-cell ER cross in Box 0:
    #    [r1c2/r1c3] =(b1) [r1c1/r2c1/r3c1] -(c1) r4c1 =(r4) r4c5 -(c5) r7c5 =(r7) r7c9
    #    Target r1c9 sees [r1c2/r1c3] (row 1) and r7c9 (col 9).
    vals2, cands2 = _blank_board(_mask(8, 9))
    for c in (
        _rc(0, 0), _rc(0, 1), _rc(0, 2), _rc(1, 0), _rc(2, 0),  # Box 0 5-cell ER cross
        _rc(3, 0), _rc(3, 4),                                   # r4 conj pair
        _rc(6, 4), _rc(6, 8),                                   # r7 conj pair
        _rc(0, 8),                                              # target r1c9
        # Break all other rows/cols/boxes (including b8 col5/col6!) so ONLY the 5-cell ER chain works:
        _rc(0, 5), _rc(1, 3), _rc(1, 5), _rc(1, 6), _rc(2, 3), _rc(2, 5), _rc(2, 7),
        _rc(4, 0), _rc(4, 1), _rc(4, 3), _rc(4, 4), _rc(4, 6), _rc(4, 8),
        _rc(5, 1), _rc(5, 2), _rc(5, 3), _rc(5, 5), _rc(5, 7), _rc(5, 8),
        _rc(7, 1), _rc(7, 2), _rc(7, 3), _rc(7, 4), _rc(7, 5), _rc(7, 6), _rc(7, 7), _rc(7, 8),
        _rc(8, 0), _rc(8, 2), _rc(8, 3), _rc(8, 4), _rc(8, 5), _rc(8, 6), _rc(8, 7), _rc(8, 8),
    ):
        cands2[c] |= BIT[1]
    b2 = Board.from_candidates(vals2, cands2)
    assert find_x_chain(b2, build_aux_views(b2)) is None
    step2 = find_grouped_x_chain(b2, build_aux_views(b2))
    assert step2 is not None
    assert step2.tech == Tech.X_CHAIN
    assert "[len=5]" in step2.detail
    assert (_rc(0, 8), 1) in step2.eliminations


def test_cnl_simple_ring_revisit_and_non_simple_parent_recovery() -> None:
    from techniques.tier4 import (
        LinkGraph,
        NUM_NODES,
        _continuous_loop_eliminations,
        _find_chain,
        _find_simple_ring_path,
    )

    # 1. Revisit closure: s=n0 has direct depth-1 strong link to t=n3 (0 elims),
    #    AND depth-3 simple ring n0 = n1 - n2 = n3 - n0 with elimination target n4 on (n1, n2).
    #    Starting at s=n0 MUST close the depth-3 CNL via revisit check!
    n_nodes = NUM_NODES
    s_sets: list[set[int]] = [set() for _ in range(n_nodes)]
    w_sets: list[set[int]] = [set() for _ in range(n_nodes)]
    n0, n1, n2, n3, n4 = (0, 9, 18, 27, 36)
    for a_n, b_n in ((n0, n1), (n0, n3), (n2, n3)):
        s_sets[a_n].add(b_n)
        s_sets[b_n].add(a_n)
    for a_n, b_n in ((n1, n2), (n3, n0), (n1, n4), (n2, n4)):
        w_sets[a_n].add(b_n)
        w_sets[b_n].add(a_n)
    g1 = LinkGraph(
        cand_cells_mask=(0,) * 10,
        is_bivalue_cell=(False,) * 81,
        strong_cell=tuple(() for _ in range(n_nodes)),
        strong_unit=tuple(() for _ in range(n_nodes)),
        strong_all=tuple(tuple(sorted(st)) for st in s_sets),
        weak_peer=tuple(() for _ in range(n_nodes)),
        weak_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_bivalue_peer=tuple(() for _ in range(n_nodes)),
        weak_bivalue_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_all=tuple(tuple(sorted(st)) for st in w_sets),
        weak_all_set=tuple(frozenset(st) for st in w_sets),
    )
    step1 = _find_chain(g1, "aic", max_depth=6)
    assert step1 is not None
    assert "Continuous Loop [len=4]" in step1.detail
    assert step1.eliminations == ((4, 1),)

    # 2. Simple-ring DAG fallback when single-parent path is non-simple (or has 0 elims):
    #    Verify _find_simple_ring_path skips repeated node n1 at layer 4 and recovers the
    #    simple depth-5 ring [n0, n1, n2, n3, n4, n5] with eliminations on BOTH weak links.
    s2: list[set[int]] = [set() for _ in range(n_nodes)]
    w2: list[set[int]] = [set() for _ in range(n_nodes)]
    n0, n1, n2, n3, n4, n5, t_end, t_mid = (0, 9, 18, 27, 36, 45, 54, 63)
    for a_n, b_n in ((n0, n1), (n2, n3), (n1, n5), (n4, n5)):
        s2[a_n].add(b_n)
        s2[b_n].add(a_n)
    for a_n, b_n in (
        (n1, n2),
        (n3, n1),
        (n3, n4),
        (n5, n0),
        (n0, t_end),
        (n5, t_end),
        (n3, t_mid),
        (n4, t_mid),
    ):
        w2[a_n].add(b_n)
        w2[b_n].add(a_n)
    g2 = LinkGraph(
        cand_cells_mask=(0,) * 10,
        is_bivalue_cell=(False,) * 81,
        strong_cell=tuple(() for _ in range(n_nodes)),
        strong_unit=tuple(() for _ in range(n_nodes)),
        strong_all=tuple(tuple(sorted(st)) for st in s2),
        weak_peer=tuple(() for _ in range(n_nodes)),
        weak_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_bivalue_peer=tuple(() for _ in range(n_nodes)),
        weak_bivalue_peer_set=tuple(frozenset() for _ in range(n_nodes)),
        weak_all=tuple(tuple(sorted(st)) for st in w2),
        weak_all_set=tuple(frozenset(st) for st in w2),
    )
    dist_off = [-1] * n_nodes
    dist_on = [-1] * n_nodes
    dist_off[n0] = 0
    dist_on[n1] = 1
    dist_off[n2] = 2
    dist_on[n3] = 3
    dist_off[n1] = 4  # smaller index -> single-parent BFS would pick non-simple parent_on[n5]=n1
    dist_off[n4] = 4
    dist_on[n5] = 5
    res2 = _find_simple_ring_path(
        n0,
        n5,
        5,
        dist_off,
        dist_on,
        g2.strong_all,
        g2.weak_all,
        lambda p: _continuous_loop_eliminations(g2, "aic", p),
    )
    assert res2 is not None
    ring_path, ring_elims = res2
    assert ring_path == [n0, n1, n2, n3, n4, n5]
    assert ring_elims == ((6, 1), (7, 1))


def test_bug_plus_one_positive_negatives_and_scorer_integration() -> None:
    from board import solve_unique
    from defs import ScorerConfig
    from scorer import score_puzzle
    from sdkb_io import parse_grid_str

    # Genuine 17-clue puzzle reaching a textbook BUG+1 endgame at r7c4=9
    grid = parse_grid_str(
        "000406000"
        "050000003"
        "000120000"
        "200000000"
        "004000000"
        "000095007"
        "000000200"
        "001300400"
        "070008000"
    )
    sol = solve_unique(grid)
    assert sol is not None

    # 1. End-to-end scorer integration (allow_uniqueness=True vs False)
    res_on = score_puzzle(
        grid,
        ScorerConfig(allow_uniqueness=True, debug_verify_with_oracle=True, record_trace=True),
    )
    assert res_on.solved is True
    assert res_on.base_tier == 3
    assert res_on.final_tier == 3
    assert res_on.stalls == (0, 0, 6, 1, 0, 0)
    assert res_on.elim_steps == sum(res_on.stalls[2:5])
    assert res_on.total_steps == res_on.fill_steps + res_on.elim_steps
    assert res_on.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)
    assert res_on.trace is not None
    bug_indices = [i for i, s in enumerate(res_on.trace) if s.detail.startswith("BUG+1")]
    assert len(bug_indices) == 1
    bug_idx = bug_indices[0]
    bug_step_trace = res_on.trace[bug_idx]
    assert bug_step_trace.tech == Tech.UNIQUE_RECTANGLE
    assert bug_step_trace.tier == 3
    assert bug_step_trace.placements == ((_rc(6, 3), 9),)
    assert bug_step_trace.eliminations == ()
    assert bug_step_trace.detail == "BUG+1 r7c4=9"
    assert sol[_rc(6, 3)] == 9

    res_off = score_puzzle(
        grid,
        ScorerConfig(allow_uniqueness=False, debug_verify_with_oracle=True, record_trace=True),
    )
    assert res_off.solved is True
    assert res_off.base_tier == 4
    assert res_off.final_tier == 4
    assert (res_off.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)) == 0
    assert res_off.trace is not None
    assert all(not s.detail.startswith("BUG+1") for s in res_off.trace)

    # 2. Replay up to the exact BUG+1 board state for direct positive & negative tests
    bug_board = Board.from_grid(grid)
    for st in res_on.trace[:bug_idx]:
        for c, d in st.placements:
            assert bug_board.place(c, d)
        for c, d in st.eliminations:
            bug_board.eliminate(c, d)

    p = _rc(6, 3)
    direct = find_bug_plus_one(bug_board)
    assert direct is not None
    assert direct.tech == Tech.UNIQUE_RECTANGLE
    assert direct.tier == 3
    assert direct.placements == ((p, 9),)
    assert direct.eliminations == ()
    assert direct.detail == "BUG+1 r7c4=9"

    base_vals = list(bug_board.values)
    base_cands = list(bug_board.cands)
    other_biv = next(c for c in range(81) if base_vals[c] == 0 and c != p)

    # Neg 1: Pure BUG (0 trivalue cells) -> None
    c_pure = list(base_cands)
    c_pure[p] &= ALL ^ BIT[9]
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_pure)) is None

    # Neg 2: BUG+2 (2 trivalue cells) -> None
    c_bug2 = list(base_cands)
    extra_d = next(d for d in range(1, 10) if not (c_bug2[other_biv] & BIT[d]))
    c_bug2[other_biv] |= BIT[extra_d]
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_bug2)) is None

    # Neg 3: Trivalue cell upgraded to 4 candidates -> None
    c_quad = list(base_cands)
    extra_p = next(d for d in range(1, 10) if not (c_quad[p] & BIT[d]))
    c_quad[p] |= BIT[extra_p]
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_quad)) is None

    # Neg 4: Naked Single present (1-candidate empty cell) -> None
    c_ns = list(base_cands)
    c_ns[other_biv] &= c_ns[other_biv] - 1
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_ns)) is None

    # Neg 5: Unit-count violation (swap one digit in a bivalue cell -> count 1 / count 3) -> None
    c_uviol = list(base_cands)
    # Pick a bivalue cell in a row with >=3 unplaced digits so an alternate unplaced digit exists
    biv_uviol = next(
        c
        for c in range(81)
        if base_vals[c] == 0
        and c != p
        and sum(1 for rc in ROWS[c // 9] if base_vals[rc] == 0) >= 3
    )
    biv_digits = [d for d in range(1, 10) if c_uviol[biv_uviol] & BIT[d]]
    row_placed = 0
    for c in ROWS[biv_uviol // 9]:
        if base_vals[c] != 0:
            row_placed |= BIT[base_vals[c]]
    alt_d = next(
        d
        for d in range(1, 10)
        if not (row_placed & BIT[d]) and not (c_uviol[biv_uviol] & BIT[d])
    )
    c_uviol[biv_uviol] = (c_uviol[biv_uviol] ^ BIT[biv_digits[0]]) | BIT[alt_d]
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_uviol)) is None

    # Neg 6: Candidate in trivalue cell p collides with a placed digit in ROW[p] -> None
    c_mis = list(base_cands)
    placed_in_p_row = next(base_vals[c] for c in ROWS[p // 9] if base_vals[c] != 0)
    c_mis[p] = (c_mis[p] ^ BIT[9]) | BIT[placed_in_p_row]
    assert find_bug_plus_one(Board.from_candidates(base_vals, c_mis)) is None

    # Neg 7: Duplicate placed digit guard in a unit -> None
    v_dup = list(base_vals)
    c_dup = list(base_cands)
    filled_in_r0 = [c for c in ROWS[0] if v_dup[c] != 0]
    assert len(filled_in_r0) >= 2
    v_dup[filled_in_r0[1]] = v_dup[filled_in_r0[0]]
    c_dup[filled_in_r0[1]] = BIT[v_dup[filled_in_r0[0]]]
    assert find_bug_plus_one(Board.from_candidates(v_dup, c_dup)) is None

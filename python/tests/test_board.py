"""Unit tests for python/board.py (Board operations & MRV solution oracle)."""

import pytest

from board import Board, InvalidPuzzleError, count_solutions, solve_unique
from sdkb_io import parse_grid_str
from tables import ALL, BIT, PEERS

# Arto Inkala 2012 (from SDKB_FORMAT.md §8)
INKALA_2012 = (
    "800000000"
    "003600000"
    "070090200"
    "050007000"
    "000045700"
    "000100030"
    "001000068"
    "008500010"
    "090000400"
)
INKALA_2012_SOL = (
    "812753649"
    "943682175"
    "675491283"
    "154237896"
    "369845721"
    "287169534"
    "521974368"
    "438526917"
    "796318452"
)


def test_place_and_eliminate() -> None:
    b = Board.empty()
    assert b.empty_cells == 81
    assert b.place(0, 5) is True
    assert b.empty_cells == 80
    assert b.values[0] == 5
    assert b.cands[0] == BIT[5]
    for p in PEERS[0]:
        assert (b.cands[p] & BIT[5]) == 0

    # Eliminating an existing candidate returns True, then False
    assert b.eliminate(1, 3) is True
    assert b.eliminate(1, 3) is False
    assert (b.cands[1] & BIT[3]) == 0

    # Placing a conflicting digit in a peer fails
    assert b.place(1, 5) is False


def test_from_grid_conflict_raises() -> None:
    bad = [0] * 81
    bad[0] = 7
    bad[1] = 7  # same row conflict
    with pytest.raises(InvalidPuzzleError):
        Board.from_grid(bad)


def test_from_candidates() -> None:
    vals = [0] * 81
    cands = [ALL] * 81
    vals[0] = 1
    cands[0] = BIT[1]
    cands[1] = BIT[2] | BIT[3]
    b = Board.from_candidates(vals, cands)
    assert b.empty_cells == 80
    assert b.cands[1] == (BIT[2] | BIT[3])
    assert not b.has_contradiction()
    b.eliminate(1, 2)
    b.eliminate(1, 3)
    assert b.has_contradiction()


def test_solve_unique_arto_inkala_2012() -> None:
    grid = parse_grid_str(INKALA_2012)
    expected = parse_grid_str(INKALA_2012_SOL)
    sol = solve_unique(grid)
    assert sol == expected
    assert count_solutions(grid, limit=2) == 1
    solved_board = Board.from_grid(sol)
    assert solved_board.is_valid_solution()


def test_multi_solution_and_unsolvable() -> None:
    # Empty grid has many solutions
    empty = [0] * 81
    assert count_solutions(empty, limit=2) == 2
    assert solve_unique(empty) is None

    # Grid with conflicting givens has 0 solutions
    conflict = [0] * 81
    conflict[0] = 4
    conflict[9] = 4  # same column
    assert count_solutions(conflict, limit=2) == 0
    assert solve_unique(conflict) is None

    # Valid givens but 0 solutions (row 0 has 1..8, cell 8 has 9 blocked in col 8)
    impossible = [0] * 81
    for c in range(8):
        impossible[c] = c + 1
    impossible[17] = 9  # r2c9 = 9 blocks 9 in r1c9
    assert count_solutions(impossible, limit=2) == 0
    assert solve_unique(impossible) is None

"""Tests for python/board.py (P0.2)."""

import pytest

from board import Board, InvalidPuzzle, count_solutions, is_valid_solution, solve_unique
from sdkb_io import parse_grid
from tables import ALL, PEERS, bit


INKALA_2012 = (
    "800000000003600000070090200050007000000045700000100030001000068008500010090000400"
)
INKALA_2012_SOLUTION = (
    "812753649943682175675491283154237896369845721287169534521974368438526917796318452"
)


def test_place_and_eliminate():
    b = Board()
    assert b.empty_cells == 81
    b.place(0, 5)
    assert b.empty_cells == 80
    assert b.values[0] == 5
    assert b.cands[0] == bit(5)
    for p in PEERS[0]:
        assert not (b.cands[p] & bit(5))
    # Eliminate an existing candidate once -> True, second time -> False
    assert b.eliminate(1, 3) is True
    assert b.eliminate(1, 3) is False
    assert not (b.cands[1] & bit(3))
    # Eliminating on a filled cell -> False
    assert b.eliminate(0, 5) is False


def test_conflicting_givens_raise():
    g = [0] * 81
    g[0] = 5
    g[1] = 5  # same row
    with pytest.raises(InvalidPuzzle):
        Board.from_grid(g)

    with pytest.raises(InvalidPuzzle):
        Board.from_grid([0] * 80)

    bad = [0] * 81
    bad[0] = 10
    with pytest.raises(InvalidPuzzle):
        Board.from_grid(bad)


def test_solve_unique_arto_inkala():
    grid = parse_grid(INKALA_2012)
    sol = solve_unique(grid)
    assert sol is not None
    assert is_valid_solution(sol)
    assert "".join(str(d) for d in sol) == INKALA_2012_SOLUTION
    assert count_solutions(grid, limit=2) == 1


def test_multi_solution_and_unsolvable():
    # Empty grid has many solutions
    empty = [0] * 81
    assert count_solutions(empty, limit=2) == 2
    assert solve_unique(empty) is None

    # Remove 1 clue from Arto Inkala (strictly minimal) -> multiple solutions
    grid = parse_grid(INKALA_2012)
    grid[0] = 0
    assert count_solutions(grid, limit=2) == 2
    assert solve_unique(grid) is None

    # Contradictory puzzle: row 0 has 1..8, col 8 has 9 -> r1c9 has 0 candidates
    unsat = [0] * 81
    for c in range(8):
        unsat[c] = c + 1
    unsat[17] = 9  # r2c9 = 9, leaves r1c9 with no candidate
    assert count_solutions(unsat, limit=2) == 0
    assert solve_unique(unsat) is None


def test_from_pencilmarks_and_copy():
    # Build a simple valid board from pencilmarks
    tokens = ["123456789"] * 81
    tokens[0] = "=5"
    tokens[1] = "12"
    b = Board.from_pencilmarks(" ".join(tokens))
    assert b.values[0] == 5
    assert b.cands[0] == bit(5)
    assert b.cands[1] == (bit(1) | bit(2))
    assert b.empty_cells == 80

    b2 = b.copy()
    b2.eliminate(1, 1)
    assert b.cands[1] == (bit(1) | bit(2))
    assert b2.cands[1] == bit(2)
    assert b2.cands[2] == ALL

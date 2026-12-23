"""Tests for python/tables.py (P0.1)."""

import tables as T


def test_dimensions_and_ranges():
    assert T.N == 81
    assert T.ALL == 0x1FF
    assert len(T.UNITS) == 27
    assert len(T.ROWS) == 9
    assert len(T.COLS) == 9
    assert len(T.BOXES) == 9
    assert len(T.PEERS) == 81
    assert len(T.CELL_UNITS) == 81


def test_unit_numbering_matches_generator():
    # Generator tables.hpp: 0..8 rows, 9..17 cols, 18..26 boxes
    assert T.UNITS[0] == (0, 1, 2, 3, 4, 5, 6, 7, 8)
    assert T.UNITS[8] == (72, 73, 74, 75, 76, 77, 78, 79, 80)
    assert T.UNITS[9] == (0, 9, 18, 27, 36, 45, 54, 63, 72)
    assert T.UNITS[17] == (8, 17, 26, 35, 44, 53, 62, 71, 80)
    assert T.UNITS[18] == (0, 1, 2, 9, 10, 11, 18, 19, 20)
    assert T.UNITS[26] == (60, 61, 62, 69, 70, 71, 78, 79, 80)


def test_peers_and_symmetry():
    for i in range(81):
        peers = T.PEERS[i]
        assert len(peers) == 20
        assert list(peers) == sorted(peers)
        assert i not in peers
        for p in peers:
            assert i in T.PEER_SET[p]
            assert T.ROW[i] == T.ROW[p] or T.COL[i] == T.COL[p] or T.BOX[i] == T.BOX[p]


def test_box_line_intersections():
    assert len(T.BOX_LINE_INTERSECTIONS) == 54
    # Box 0 intersects rows 0..2 and cols 9..11
    assert T.BOX_LINE_INTERSECTIONS[(0, 0)] == (0, 1, 2)
    assert T.BOX_LINE_INTERSECTIONS[(0, 9)] == (0, 9, 18)
    assert (0, 3) not in T.BOX_LINE_INTERSECTIONS
    # Box 8 intersects rows 6..8 and cols 15..17
    assert T.BOX_LINE_INTERSECTIONS[(8, 8)] == (78, 79, 80)
    assert T.BOX_LINE_INTERSECTIONS[(8, 17)] == (62, 71, 80)
    for (b, u), cells in T.BOX_LINE_INTERSECTIONS.items():
        assert len(cells) == 3
        assert set(cells) == set(T.BOXES[b]) & set(T.UNITS[u])


def test_bit_helpers_and_names():
    assert T.POPCOUNT[0] == 0
    assert T.POPCOUNT[T.ALL] == 9
    assert T.DIGITS_OF[0] == ()
    assert T.DIGITS_OF[T.bit(1) | T.bit(5) | T.bit(9)] == (1, 5, 9)
    assert T.cell_name(0) == "r1c1"
    assert T.cell_name(80) == "r9c9"
    assert T.unit_name(0) == "row 1"
    assert T.unit_name(9) == "col 1"
    assert T.unit_name(18) == "box 1"
    assert T.unit_name(26) == "box 9"

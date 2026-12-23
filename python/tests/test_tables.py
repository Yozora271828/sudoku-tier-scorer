"""Unit tests for python/tables.py topology invariants and generator parity."""

from tables import (
    ALL,
    ALL_CELLS_MASK,
    BIT,
    BOX,
    BOX_COLS,
    BOX_LINE_INTERSECTIONS,
    BOX_ROWS,
    BOXES,
    CELL_BIT,
    CELL_UNITS,
    COL,
    COLS,
    DIGITS_OF,
    LINE_BOXES,
    LSB_DIGIT,
    N,
    PEER_MASK,
    PEER_SET,
    PEERS,
    POPCOUNT,
    ROW,
    ROWS,
    UNITS,
    UR_RECTS,
    cell_name,
)


def test_unit_numbering_matches_sudoku_generator() -> None:
    assert len(UNITS) == 27
    # 0..8 rows
    for r in range(9):
        assert UNITS[r] == ROWS[r]
        assert UNITS[r] == tuple(r * 9 + c for c in range(9))
    # 9..17 cols
    for c in range(9):
        assert UNITS[9 + c] == COLS[c]
        assert UNITS[9 + c] == tuple(r * 9 + c for r in range(9))
    # 18..26 boxes
    for b in range(9):
        assert UNITS[18 + b] == BOXES[b]
        br, bc = (b // 3) * 3, (b % 3) * 3
        expected = tuple((br + dr) * 9 + (bc + dc) for dr in range(3) for dc in range(3))
        assert UNITS[18 + b] == expected


def test_peers_and_memberships() -> None:
    for i in range(N):
        assert len(PEERS[i]) == 20
        assert list(PEERS[i]) == sorted(PEERS[i])
        assert i not in PEER_SET[i]
        # Symmetry: j in peers[i] <=> i in peers[j]
        for j in PEERS[i]:
            assert i in PEER_SET[j]
        # Exact 3 unit memberships
        ru, cu, bu = CELL_UNITS[i]
        assert ru == ROW[i]
        assert cu == 9 + COL[i]
        assert bu == 18 + BOX[i]
        assert i in UNITS[ru] and i in UNITS[cu] and i in UNITS[bu]


def test_box_line_intersections() -> None:
    assert len(BOX_LINE_INTERSECTIONS) == 54  # 9 boxes x (3 rows + 3 cols)
    for b in range(9):
        assert len(BOX_ROWS[b]) == 3
        assert len(BOX_COLS[b]) == 3
        for u in BOX_ROWS[b] + BOX_COLS[b]:
            cells = BOX_LINE_INTERSECTIONS[(b, u)]
            assert len(cells) == 3
            assert all(c in BOXES[b] and c in UNITS[u] for c in cells)
    for u in range(18):
        assert len(LINE_BOXES[u]) == 3
        union = set()
        for b in LINE_BOXES[u]:
            union.update(BOX_LINE_INTERSECTIONS[(b, u)])
        assert union == set(UNITS[u])


def test_bitmask_tables() -> None:
    assert POPCOUNT[0] == 0
    assert POPCOUNT[ALL] == 9
    assert LSB_DIGIT[0] == 0
    for d in range(1, 10):
        assert BIT[d] == (1 << (d - 1))
        assert POPCOUNT[BIT[d]] == 1
        assert DIGITS_OF[BIT[d]] == (d,)
        assert LSB_DIGIT[BIT[d]] == d
    assert DIGITS_OF[BIT[2] | BIT[5] | BIT[9]] == (2, 5, 9)
    assert LSB_DIGIT[BIT[5] | BIT[9]] == 5
    assert cell_name(0) == "r1c1"
    assert cell_name(80) == "r9c9"


def test_ur_rects_invariants() -> None:
    assert len(UR_RECTS) == 486
    # Strictly canonical lexicographic order
    assert list(UR_RECTS) == sorted(UR_RECTS)
    assert len(set(UR_RECTS)) == 486
    for q0, q1, q2, q3 in UR_RECTS:
        assert q0 < q1 < q2 < q3
        assert ROW[q0] == ROW[q1] and ROW[q2] == ROW[q3]
        assert COL[q0] == COL[q2] and COL[q1] == COL[q3]
        boxes = {BOX[q0], BOX[q1], BOX[q2], BOX[q3]}
        assert len(boxes) == 2
        # Two cells in each box
        assert sum(1 for q in (q0, q1, q2, q3) if BOX[q] == BOX[q0]) == 2


def test_cell_bit_and_peer_mask_equivalence() -> None:
    assert ALL_CELLS_MASK == (1 << N) - 1
    assert ALL_CELLS_MASK.bit_count() == N
    for i in range(N):
        assert CELL_BIT[i] == (1 << i)
        assert PEER_MASK[i].bit_count() == 20
        assert (PEER_MASK[i] & CELL_BIT[i]) == 0
        for j in range(N):
            assert bool(PEER_MASK[i] & CELL_BIT[j]) == (j in PEER_SET[i])

"""Precomputed Sudoku topology and bitmask lookup tables.

Unit numbering matches sudoku-generator/include/core/tables.hpp verbatim:
  - Units 0..8   : rows 0..8
  - Units 9..17  : cols 0..8
  - Units 18..26 : boxes 0..8 (row-major within each 3x3 box)
"""

from __future__ import annotations

N: int = 81
ALL: int = 0x1FF  # bits 0..8 represent digits 1..9

# Per-cell coordinates
ROW: tuple[int, ...] = tuple(i // 9 for i in range(N))
COL: tuple[int, ...] = tuple(i % 9 for i in range(N))
BOX: tuple[int, ...] = tuple((i // 9 // 3) * 3 + (i % 9 // 3) for i in range(N))

# Units (27 total)
ROWS: tuple[tuple[int, ...], ...] = tuple(
    tuple(r * 9 + c for c in range(9)) for r in range(9)
)
COLS: tuple[tuple[int, ...], ...] = tuple(
    tuple(r * 9 + c for r in range(9)) for c in range(9)
)
BOXES: tuple[tuple[int, ...], ...] = tuple(
    tuple(
        ((b // 3) * 3 + dr) * 9 + ((b % 3) * 3 + dc)
        for dr in range(3)
        for dc in range(3)
    )
    for b in range(9)
)
UNITS: tuple[tuple[int, ...], ...] = ROWS + COLS + BOXES

UNIT_NAMES: tuple[str, ...] = (
    tuple(f"r{r + 1}" for r in range(9))
    + tuple(f"c{c + 1}" for c in range(9))
    + tuple(f"b{b + 1}" for b in range(9))
)

# For each cell: (row_unit, col_unit, box_unit)
CELL_UNITS: tuple[tuple[int, int, int], ...] = tuple(
    (ROW[i], 9 + COL[i], 18 + BOX[i]) for i in range(N)
)

# 20 unique peers per cell, in ascending cell index order
PEERS: tuple[tuple[int, ...], ...] = tuple(
    tuple(
        j
        for j in range(N)
        if j != i and (ROW[j] == ROW[i] or COL[j] == COL[i] or BOX[j] == BOX[i])
    )
    for i in range(N)
)
PEER_SET: tuple[frozenset[int], ...] = tuple(frozenset(p) for p in PEERS)

# 81-bit cell masks (bit c = cell c) for fast Tier 4 chain/ALS intersection
ALL_CELLS_MASK: int = (1 << N) - 1
CELL_BIT: tuple[int, ...] = tuple(1 << i for i in range(N))
PEER_MASK: tuple[int, ...] = tuple(
    sum(1 << j for j in PEERS[i]) for i in range(N)
)

# Box-line intersection tables
BOX_ROWS: tuple[tuple[int, int, int], ...] = tuple(
    ((b // 3) * 3, (b // 3) * 3 + 1, (b // 3) * 3 + 2) for b in range(9)
)
BOX_COLS: tuple[tuple[int, int, int], ...] = tuple(
    (9 + (b % 3) * 3, 9 + (b % 3) * 3 + 1, 9 + (b % 3) * 3 + 2) for b in range(9)
)

# Map (box_idx 0..8, line_unit 0..17) -> 3 intersecting cells in ascending order
BOX_LINE_INTERSECTIONS: dict[tuple[int, int], tuple[int, int, int]] = {}
for _b in range(9):
    _bset = set(BOXES[_b])
    for _u in BOX_ROWS[_b] + BOX_COLS[_b]:
        _inter = tuple(sorted(_bset.intersection(UNITS[_u])))
        assert len(_inter) == 3
        BOX_LINE_INTERSECTIONS[(_b, _u)] = _inter

# For each line unit u (0..17), the 3 box indices (0..8) it intersects
LINE_BOXES: tuple[tuple[int, int, int], ...] = tuple(
    tuple(b for b in range(9) if (b, u) in BOX_LINE_INTERSECTIONS)
    for u in range(18)
)

# Bitmask helpers (indexed by digit 1..9 or 9-bit mask 0..511)
BIT: tuple[int, ...] = (0,) + tuple(1 << (d - 1) for d in range(1, 10))
POPCOUNT: tuple[int, ...] = tuple(bin(m).count("1") for m in range(ALL + 1))
DIGITS_OF: tuple[tuple[int, ...], ...] = tuple(
    tuple(d for d in range(1, 10) if (m >> (d - 1)) & 1) for m in range(ALL + 1)
)
LSB_DIGIT: tuple[int, ...] = tuple(
    0 if m == 0 else DIGITS_OF[m][0] for m in range(ALL + 1)
)


# 486 valid 2-box Unique Rectangle cell quadruples in canonical lexicographic order
# (top-left, top-right, bottom-left, bottom-right)
UR_RECTS: tuple[tuple[int, int, int, int], ...] = tuple(
    sorted(
        (r1 * 9 + c1, r1 * 9 + c2, r2 * 9 + c1, r2 * 9 + c2)
        for r1 in range(9)
        for r2 in range(r1 + 1, 9)
        for c1 in range(9)
        for c2 in range(c1 + 1, 9)
        if (r1 // 3 == r2 // 3) != (c1 // 3 == c2 // 3)
    )
)


def cell_name(cell: int) -> str:
    """Return 1-indexed human-readable cell coordinate (e.g. 'r1c1')."""
    return f"r{ROW[cell] + 1}c{COL[cell] + 1}"


def _verify_tables() -> None:
    assert len(UNITS) == 27
    for u in range(27):
        unit = UNITS[u]
        assert len(unit) == 9 and len(set(unit)) == 9
        assert all(0 <= c < N for c in unit)
    for i in range(N):
        peers = PEERS[i]
        assert len(peers) == 20 and len(set(peers)) == 20
        assert i not in peers
        memberships = sum(1 for u in range(27) if i in UNITS[u])
        assert memberships == 3
        assert PEER_MASK[i].bit_count() == 20
        assert (PEER_MASK[i] & CELL_BIT[i]) == 0
    assert len(BOX_LINE_INTERSECTIONS) == 54
    assert len(UR_RECTS) == 486
    for q0, q1, q2, q3 in UR_RECTS:
        assert q0 < q1 < q2 < q3
        assert len({BOX[q0], BOX[q1], BOX[q2], BOX[q3]}) == 2


_verify_tables()

"""Precomputed Sudoku topology tables.

Mirrors ``sudoku-generator/include/core/tables.hpp`` exactly (Design.md §2.4):
  * cell ``i = row * 9 + col``
  * units 0..8 = rows, 9..17 = cols, 18..26 = boxes
  * cells inside a unit are listed in ascending row-major order
  * peers are listed in ascending cell order
"""

from __future__ import annotations

N = 81
ALL = 0x1FF  # bits 0..8 represent digits 1..9

ROW: tuple[int, ...] = tuple(i // 9 for i in range(N))
COL: tuple[int, ...] = tuple(i % 9 for i in range(N))
BOX: tuple[int, ...] = tuple((i // 27) * 3 + (i % 9) // 3 for i in range(N))

ROWS: tuple[tuple[int, ...], ...] = tuple(tuple(r * 9 + c for c in range(9)) for r in range(9))
COLS: tuple[tuple[int, ...], ...] = tuple(tuple(r * 9 + c for r in range(9)) for c in range(9))
BOXES: tuple[tuple[int, ...], ...] = tuple(
    tuple(((b // 3) * 3 + dr) * 9 + (b % 3) * 3 + dc for dr in range(3) for dc in range(3))
    for b in range(9)
)
UNITS: tuple[tuple[int, ...], ...] = ROWS + COLS + BOXES

ROW_UNIT0, COL_UNIT0, BOX_UNIT0 = 0, 9, 18

CELL_UNITS: tuple[tuple[int, int, int], ...] = tuple(
    (ROW[i], COL_UNIT0 + COL[i], BOX_UNIT0 + BOX[i]) for i in range(N)
)

PEERS: tuple[tuple[int, ...], ...] = tuple(
    tuple(
        j
        for j in range(N)
        if j != i and (ROW[j] == ROW[i] or COL[j] == COL[i] or BOX[j] == BOX[i])
    )
    for i in range(N)
)
PEER_SET: tuple[frozenset[int], ...] = tuple(frozenset(p) for p in PEERS)

# (box_index 0..8, line_unit 0..17) -> the 3 cells shared by that box and that line.
BOX_LINE_INTERSECTIONS: dict[tuple[int, int], tuple[int, ...]] = {}
for _b in range(9):
    for _u in range(18):
        _shared = tuple(sorted(set(BOXES[_b]) & set(UNITS[_u])))
        if _shared:
            BOX_LINE_INTERSECTIONS[(_b, _u)] = _shared

POPCOUNT: tuple[int, ...] = tuple(bin(m).count("1") for m in range(512))
DIGITS_OF: tuple[tuple[int, ...], ...] = tuple(
    tuple(d for d in range(1, 10) if (m >> (d - 1)) & 1) for m in range(512)
)


def bit(digit: int) -> int:
    """Candidate bit for ``digit`` (1..9)."""
    return 1 << (digit - 1)


def cell_name(cell: int) -> str:
    """Human-readable ``r<row>c<col>`` (1-based), e.g. ``r1c1`` for cell 0."""
    return f"r{ROW[cell] + 1}c{COL[cell] + 1}"


def unit_name(unit: int) -> str:
    """Human-readable unit name (1-based), e.g. ``row 1``, ``col 3``, ``box 9``."""
    if unit < 9:
        return f"row {unit + 1}"
    if unit < 18:
        return f"col {unit - 8}"
    return f"box {unit - 17}"


def _self_check() -> None:
    for i in range(N):
        assert len(PEERS[i]) == 20 and len(set(PEERS[i])) == 20 and i not in PEERS[i]
        assert sum(1 for u in UNITS if i in u) == 3
        for u in CELL_UNITS[i]:
            assert i in UNITS[u]
    for u in UNITS:
        assert len(set(u)) == 9 and list(u) == sorted(u)
    assert len(BOX_LINE_INTERSECTIONS) == 54  # each box meets 3 rows + 3 cols


_self_check()

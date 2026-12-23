"""Bitmask candidate board and backtracking solution oracle."""

from __future__ import annotations

from typing import Sequence

from tables import ALL, DIGITS_OF, N, PEERS, POPCOUNT, UNITS, bit


class InvalidPuzzle(ValueError):
    """Raised for malformed grids or conflicting givens."""


def _check_grid(grid: Sequence[int]) -> None:
    if len(grid) != N:
        raise InvalidPuzzle(f"grid must have 81 cells, got {len(grid)}")
    for v in grid:
        if not (0 <= v <= 9):
            raise InvalidPuzzle(f"cell value out of range: {v}")


class Board:
    """81-cell board with 9-bit candidate masks (bit d-1 = digit d possible).

    For a filled cell, ``cands[cell] == bit(values[cell])``.
    """

    __slots__ = ("values", "cands", "empty_cells")

    def __init__(self) -> None:
        self.values: list[int] = [0] * N
        self.cands: list[int] = [ALL] * N
        self.empty_cells: int = N

    # ------------------------------------------------------------------ build
    @classmethod
    def from_grid(cls, grid: Sequence[int]) -> "Board":
        """Build a board from 81 givens (0 = empty). Raises InvalidPuzzle on conflict."""
        _check_grid(grid)
        b = cls()
        for cell, v in enumerate(grid):
            if v == 0:
                continue
            if not b.cands[cell] & bit(v):
                raise InvalidPuzzle(f"conflicting given {v} at cell {cell}")
            b.place(cell, v)
        if b.has_contradiction():
            raise InvalidPuzzle("givens leave an empty cell with no candidates")
        return b

    @classmethod
    def from_candidates(cls, values: Sequence[int], cands: Sequence[int]) -> "Board":
        """Build an arbitrary (crafted) state. No consistency checks beyond shape."""
        _check_grid(values)
        if len(cands) != N:
            raise InvalidPuzzle("cands must have 81 entries")
        b = cls()
        b.values = list(values)
        b.cands = [bit(v) if v else (c & ALL) for v, c in zip(values, cands)]
        b.empty_cells = sum(1 for v in values if v == 0)
        return b

    @classmethod
    def from_pencilmarks(cls, text: str) -> "Board":
        """Build a state from 81 whitespace-separated tokens.

        A token is either a placed digit written as ``=d`` or the candidate digits
        of an empty cell (e.g. ``1279``). Handy for crafted unit tests.
        """
        toks = text.split()
        if len(toks) != N:
            raise InvalidPuzzle(f"expected 81 tokens, got {len(toks)}")
        values, cands = [0] * N, [0] * N
        for i, t in enumerate(toks):
            if t.startswith("="):
                values[i] = int(t[1:])
                cands[i] = bit(values[i])
            else:
                m = 0
                for ch in t:
                    m |= bit(int(ch))
                cands[i] = m
        return cls.from_candidates(values, cands)

    def copy(self) -> "Board":
        b = Board.__new__(Board)
        b.values = self.values[:]
        b.cands = self.cands[:]
        b.empty_cells = self.empty_cells
        return b

    # -------------------------------------------------------------- mutation
    def place(self, cell: int, digit: int) -> None:
        """Set ``cell`` to ``digit`` and clear ``digit`` from its 20 peers."""
        if self.values[cell]:
            raise ValueError(f"cell {cell} already holds {self.values[cell]}")
        b = bit(digit)
        self.values[cell] = digit
        self.cands[cell] = b
        self.empty_cells -= 1
        inv = ~b
        cands = self.cands
        values = self.values
        for p in PEERS[cell]:
            if not values[p]:
                cands[p] &= inv

    def eliminate(self, cell: int, digit: int) -> bool:
        """Remove candidate ``digit`` from empty ``cell``. Returns True if it was present."""
        b = bit(digit)
        if self.values[cell] or not self.cands[cell] & b:
            return False
        self.cands[cell] &= ~b
        return True

    # --------------------------------------------------------------- queries
    def grid(self) -> list[int]:
        return self.values[:]

    def has_contradiction(self) -> bool:
        """True if any empty cell has no candidates or any unit cannot host a digit."""
        values, cands = self.values, self.cands
        for i in range(N):
            if not values[i] and not cands[i]:
                return True
        for unit in UNITS:
            seen = 0
            for c in unit:
                seen |= cands[c]
            if seen != ALL:
                return True
        return False

    def to_string(self, empty: str = ".") -> str:
        return "".join(str(v) if v else empty for v in self.values)


# ---------------------------------------------------------------- solver
def _solve(values: list[int], cands: list[int], limit: int, out: list[list[int]]) -> int:
    """MRV backtracking on copies. Returns number of solutions found (capped at limit)."""
    # pick empty cell with fewest candidates (lowest index on ties)
    best, best_n = -1, 10
    for i in range(N):
        if not values[i]:
            n = POPCOUNT[cands[i]]
            if n < best_n:
                best, best_n = i, n
                if n <= 1:
                    break
    if best < 0:
        out.append(values[:])
        return 1
    if best_n == 0:
        return 0
    found = 0
    for d in DIGITS_OF[cands[best]]:
        v2, c2 = values[:], cands[:]
        b = bit(d)
        v2[best] = d
        c2[best] = b
        ok = True
        inv = ~b
        for p in PEERS[best]:
            if not v2[p]:
                c2[p] &= inv
                if not c2[p]:
                    ok = False
                    break
        if not ok:
            continue
        found += _solve(v2, c2, limit - found, out)
        if found >= limit:
            break
    return found


def count_solutions(grid: Sequence[int], limit: int = 2) -> int:
    """Count solutions up to ``limit``. Conflicting givens -> 0."""
    try:
        b = Board.from_grid(grid)
    except InvalidPuzzle:
        return 0
    return _solve(b.values[:], b.cands[:], limit, [])


def solve_unique(grid: Sequence[int]) -> list[int] | None:
    """Return the unique solution, or None if the puzzle has 0 or >= 2 solutions."""
    try:
        b = Board.from_grid(grid)
    except InvalidPuzzle:
        return None
    out: list[list[int]] = []
    if _solve(b.values[:], b.cands[:], 2, out) != 1:
        return None
    return out[0]


def is_valid_solution(grid: Sequence[int]) -> bool:
    if len(grid) != N or any(not (1 <= v <= 9) for v in grid):
        return False
    return all({grid[c] for c in unit} == set(range(1, 10)) for unit in UNITS)

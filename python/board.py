"""Bitmask Sudoku board and fast MRV backtracking solution oracle."""

from __future__ import annotations

from collections.abc import Sequence

from tables import ALL, BIT, DIGITS_OF, LSB_DIGIT, N, PEERS, POPCOUNT, UNITS


class InvalidPuzzleError(ValueError):
    """Raised when a Sudoku grid has out-of-range digits or conflicting clues."""


class Board:
    """81-cell Sudoku board with 9-bit candidate bitmasks."""

    __slots__ = ("values", "cands", "empty_cells")

    def __init__(self, values: list[int], cands: list[int], empty_cells: int) -> None:
        self.values = values
        self.cands = cands
        self.empty_cells = empty_cells

    @classmethod
    def empty(cls) -> Board:
        return cls([0] * N, [ALL] * N, N)

    @classmethod
    def from_grid(cls, grid: Sequence[int]) -> Board:
        if len(grid) != N:
            raise InvalidPuzzleError(f"Expected 81 cells, got {len(grid)}")
        board = cls.empty()
        for i, v in enumerate(grid):
            if not isinstance(v, int) or not (0 <= v <= 9):
                raise InvalidPuzzleError(f"Invalid digit {v!r} at cell {i}")
            if v != 0:
                if not board.place(i, v):
                    raise InvalidPuzzleError(
                        f"Conflicting or unsatisfiable clue {v} at cell {i}"
                    )
        return board

    @classmethod
    def from_candidates(
        cls, values: Sequence[int], cands: Sequence[int]
    ) -> Board:
        """Construct a board directly from explicit values and candidate masks (for tests)."""
        if len(values) != N or len(cands) != N:
            raise InvalidPuzzleError("values and cands must both have length 81")
        vals = list(values)
        cms = list(cands)
        empty = 0
        for i in range(N):
            v = vals[i]
            m = cms[i]
            if not (0 <= v <= 9):
                raise InvalidPuzzleError(f"Invalid value {v} at cell {i}")
            if not (0 <= m <= ALL):
                raise InvalidPuzzleError(f"Invalid candidate mask {m:#x} at cell {i}")
            if v == 0:
                empty += 1
        return cls(vals, cms, empty)

    def copy(self) -> Board:
        return Board(self.values.copy(), self.cands.copy(), self.empty_cells)

    def grid(self) -> list[int]:
        return self.values.copy()

    def place(self, cell: int, digit: int) -> bool:
        """Place digit in cell and clear it from all 20 peers (no cascading).

        Returns False if the cell already holds another digit, digit is not a
        candidate for cell, or any affected empty peer loses all candidates.
        """
        bit = BIT[digit]
        cur = self.values[cell]
        if cur != 0:
            return cur == digit
        if (self.cands[cell] & bit) == 0:
            return False

        self.values[cell] = digit
        self.cands[cell] = bit
        self.empty_cells -= 1

        inv = ALL ^ bit
        cands = self.cands
        values = self.values
        ok = True
        for p in PEERS[cell]:
            cands[p] &= inv
            if values[p] == 0 and cands[p] == 0:
                ok = False
        return ok

    def eliminate(self, cell: int, digit: int) -> bool:
        """Clear digit from cell's candidates. Returns True if it was present."""
        bit = BIT[digit]
        if self.cands[cell] & bit:
            self.cands[cell] &= ALL ^ bit
            return True
        return False

    def has_contradiction(self) -> bool:
        values = self.values
        cands = self.cands
        for i in range(N):
            if values[i] == 0 and cands[i] == 0:
                return True
        return False

    def is_valid_solution(self) -> bool:
        if self.empty_cells != 0:
            return False
        values = self.values
        for unit in UNITS:
            seen = 0
            for c in unit:
                v = values[c]
                if v < 1 or v > 9:
                    return False
                seen |= BIT[v]
            if seen != ALL:
                return False
        return True


def _assign_and_propagate(
    values: list[int], cands: list[int], empty_cells: int, cell: int, digit: int
) -> tuple[bool, int]:
    """Place (cell, digit) and cascade naked singles using a stack."""
    stack = [(cell, digit)]
    while stack:
        c, d = stack.pop()
        bit = BIT[d]
        cur = values[c]
        if cur != 0:
            if cur != d:
                return False, empty_cells
            continue
        if (cands[c] & bit) == 0:
            return False, empty_cells

        values[c] = d
        cands[c] = bit
        empty_cells -= 1

        inv = ALL ^ bit
        for p in PEERS[c]:
            pm = cands[p]
            if pm & bit:
                pm &= inv
                cands[p] = pm
                if values[p] == 0:
                    if pm == 0:
                        return False, empty_cells
                    if POPCOUNT[pm] == 1:
                        stack.append((p, LSB_DIGIT[pm]))
    return True, empty_cells


def _propagate_singles(
    values: list[int], cands: list[int], empty_cells: int
) -> tuple[bool, int]:
    """Propagate both naked singles and hidden singles to a fixpoint."""
    changed = True
    while changed and empty_cells > 0:
        changed = False

        # Naked singles pass
        for i in range(N):
            if values[i] == 0:
                m = cands[i]
                if m == 0:
                    return False, empty_cells
                if POPCOUNT[m] == 1:
                    d = LSB_DIGIT[m]
                    values[i] = d
                    empty_cells -= 1
                    inv = ALL ^ m
                    for p in PEERS[i]:
                        pm = cands[p]
                        if pm & m:
                            pm &= inv
                            cands[p] = pm
                            if values[p] == 0 and pm == 0:
                                return False, empty_cells
                    changed = True

        if empty_cells == 0:
            return True, 0

        # Hidden singles pass (bit-parallel per unit)
        for u in range(27):
            unit = UNITS[u]
            placed = 0
            at_least_one = 0
            at_least_two = 0
            for c in unit:
                v = values[c]
                if v != 0:
                    placed |= BIT[v]
                else:
                    m = cands[c]
                    if m == 0:
                        return False, empty_cells
                    at_least_two |= at_least_one & m
                    at_least_one |= m
            missing = ALL ^ placed
            if (at_least_one & missing) != missing:
                return False, empty_cells
            singles = missing & (ALL ^ at_least_two)
            if singles:
                for d in DIGITS_OF[singles]:
                    bit = BIT[d]
                    target = -1
                    for c in unit:
                        if values[c] == 0 and (cands[c] & bit):
                            target = c
                            break
                    if target == -1:
                        return False, empty_cells
                    values[target] = d
                    cands[target] = bit
                    empty_cells -= 1
                    inv = ALL ^ bit
                    for p in PEERS[target]:
                        pm = cands[p]
                        if pm & bit:
                            pm &= inv
                            cands[p] = pm
                            if values[p] == 0 and pm == 0:
                                return False, empty_cells
                    changed = True

    return True, empty_cells


def _search(
    values: list[int],
    cands: list[int],
    empty_cells: int,
    limit: int,
    solutions: list[list[int]],
) -> None:
    """MRV backtracking search with NS+HS propagation, collecting up to `limit` solutions."""
    ok, empty_cells = _propagate_singles(values, cands, empty_cells)
    if not ok:
        return
    if empty_cells == 0:
        solutions.append(values.copy())
        return

    # Select empty cell with minimum remaining candidates (ties: lowest index)
    best_cell = -1
    best_cnt = 10
    for i in range(N):
        if values[i] == 0:
            cnt = POPCOUNT[cands[i]]
            if cnt == 0:
                return
            if cnt < best_cnt:
                best_cnt = cnt
                best_cell = i
                if cnt == 2:
                    break

    mask = cands[best_cell]
    for d in DIGITS_OF[mask]:
        v_copy = values.copy()
        c_copy = cands.copy()
        ok, next_empty = _assign_and_propagate(
            v_copy, c_copy, empty_cells, best_cell, d
        )
        if ok:
            _search(v_copy, c_copy, next_empty, limit, solutions)
            if len(solutions) >= limit:
                return


def _init_solver_state(
    grid: Sequence[int],
) -> tuple[list[int], list[int], int] | None:
    if len(grid) != N:
        return None
    values = [0] * N
    cands = [ALL] * N
    empty_cells = N
    for i, v in enumerate(grid):
        if not isinstance(v, int) or not (0 <= v <= 9):
            return None
        if v != 0:
            ok, empty_cells = _assign_and_propagate(
                values, cands, empty_cells, i, v
            )
            if not ok:
                return None
    return values, cands, empty_cells


def count_solutions(grid: Sequence[int], limit: int = 2) -> int:
    """Count solutions to `grid`, stopping once `limit` solutions are found."""
    if limit <= 0:
        return 0
    state = _init_solver_state(grid)
    if state is None:
        return 0
    values, cands, empty_cells = state
    solutions: list[list[int]] = []
    _search(values, cands, empty_cells, limit, solutions)
    return len(solutions)


def solve_unique(grid: Sequence[int]) -> list[int] | None:
    """Return the unique 81-digit solution if exactly 1 exists, else None."""
    state = _init_solver_state(grid)
    if state is None:
        return None
    values, cands, empty_cells = state
    solutions: list[list[int]] = []
    _search(values, cands, empty_cells, 2, solutions)
    if len(solutions) == 1:
        return solutions[0]
    return None

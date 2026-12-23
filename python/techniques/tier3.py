"""Tier 3 (Fixed Cross-Unit Patterns) detectors.

Finalized human-cognitive canonical scan order (Design.md §4, v1.1):
  1. X_WING            (bit 13)
  2. SKYSCRAPER        (bit 12)
  3. TWO_STRING_KITE   (bit 14)
  4. EMPTY_RECTANGLE   (bit 15)
  5. XY_WING           (bit 17)
  6. W_WING            (bit 16)
  7. XYZ_WING          (bit 19)
  8. SWORDFISH         (bit 18)
  9. UNIQUE_RECTANGLE  (bit  9 — Type 1 -> Type 2 -> Type 4; gated by allow_uniqueness)
 10. NAKED_QUAD        (bit 10 — reuses find_naked_subset(k=4), tier=3, single-unit scope)
 11. HIDDEN_QUAD       (bit 11 — reuses find_hidden_subset(k=4), tier=3)
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from itertools import combinations

from board import Board
from defs import ScorerConfig, Step, Tech
from tables import (
    ALL,
    BIT,
    BOX,
    BOX_COLS,
    BOX_ROWS,
    BOXES,
    CELL_UNITS,
    COL,
    COLS,
    DIGITS_OF,
    LSB_DIGIT,
    N,
    PEER_SET,
    PEERS,
    POPCOUNT,
    ROW,
    ROWS,
    UNIT_NAMES,
    UNITS,
    UR_RECTS,
    cell_name,
)
from techniques.tier2 import find_hidden_subset, find_naked_subset

Detector = Callable[[Board], Step | None]


# ---------------------------------------------------------------------------
# Fish (X-Wing & Swordfish)
# ---------------------------------------------------------------------------


def _basic_fish(board: Board, size: int) -> Step | None:
    """Detect basic size x size fish (size=2 X-Wing, size=3 Swordfish)."""
    if size == 2:
        tech, label = Tech.X_WING, "X-Wing"
    elif size == 3:
        tech, label = Tech.SWORDFISH, "Swordfish"
    else:
        raise ValueError(f"Unsupported fish size: {size}")

    values = board.values
    cands = board.cands

    for d in range(1, 10):
        bit = BIT[d]

        # Row-based fish (rows -> cols)
        elig_rows: list[tuple[int, int]] = []
        for r in range(9):
            col_mask = 0
            for c in range(9):
                cell = r * 9 + c
                if values[cell] == 0 and (cands[cell] & bit):
                    col_mask |= 1 << c
            cnt = POPCOUNT[col_mask]
            if 2 <= cnt <= size:
                elig_rows.append((r, col_mask))

        if len(elig_rows) >= size:
            for comb in combinations(elig_rows, size):
                cover_mask = 0
                for _, cm in comb:
                    cover_mask |= cm
                if POPCOUNT[cover_mask] != size:
                    continue
                base_rows = {r for r, _ in comb}
                cover_cols = [c for c in range(9) if (cover_mask >> c) & 1]
                elims: list[tuple[int, int]] = []
                for r in range(9):
                    if r in base_rows:
                        continue
                    for c in cover_cols:
                        cell = r * 9 + c
                        if values[cell] == 0 and (cands[cell] & bit):
                            elims.append((cell, d))
                if elims:
                    rs = ",".join(f"r{r + 1}" for r, _ in comb)
                    cs = ",".join(f"c{c + 1}" for c in cover_cols)
                    return Step(
                        tech=tech,
                        tier=3,
                        eliminations=tuple(elims),
                        detail=f"{label} d={d} [{rs}]->[{cs}]",
                    )

        # Col-based fish (cols -> rows)
        elig_cols: list[tuple[int, int]] = []
        for c in range(9):
            row_mask = 0
            for r in range(9):
                cell = r * 9 + c
                if values[cell] == 0 and (cands[cell] & bit):
                    row_mask |= 1 << r
            cnt = POPCOUNT[row_mask]
            if 2 <= cnt <= size:
                elig_cols.append((c, row_mask))

        if len(elig_cols) >= size:
            for comb in combinations(elig_cols, size):
                cover_mask = 0
                for _, rm in comb:
                    cover_mask |= rm
                if POPCOUNT[cover_mask] != size:
                    continue
                base_cols = {c for c, _ in comb}
                cover_rows = [r for r in range(9) if (cover_mask >> r) & 1]
                elims = []
                for r in cover_rows:
                    for c in range(9):
                        if c in base_cols:
                            continue
                        cell = r * 9 + c
                        if values[cell] == 0 and (cands[cell] & bit):
                            elims.append((cell, d))
                if elims:
                    cs = ",".join(f"c{c + 1}" for c, _ in comb)
                    rs = ",".join(f"r{r + 1}" for r in cover_rows)
                    return Step(
                        tech=tech,
                        tier=3,
                        eliminations=tuple(elims),
                        detail=f"{label} d={d} [{cs}]->[{rs}]",
                    )

    return None


def find_x_wing(board: Board) -> Step | None:
    """Detect 2x2 basic fish (rows->cols, then cols->rows)."""
    return _basic_fish(board, size=2)


def find_swordfish(board: Board) -> Step | None:
    """Detect 3x3 basic fish (rows->cols, then cols->rows)."""
    return _basic_fish(board, size=3)


# ---------------------------------------------------------------------------
# Single-Digit Short Chains (Skyscraper, 2-String Kite, Empty Rectangle)
# ---------------------------------------------------------------------------


def find_skyscraper(board: Board) -> Step | None:
    """Two conjugate pairs on digit d in parallel lines sharing exactly one cover line."""
    values = board.values
    cands = board.cands

    for d in range(1, 10):
        bit = BIT[d]

        # Row-based skyscrapers (shared column base)
        conj_rows: list[tuple[int, int, int]] = []
        for r in range(9):
            pos = [c for c in ROWS[r] if values[c] == 0 and (cands[c] & bit)]
            if len(pos) == 2:
                conj_rows.append((r, pos[0], pos[1]))

        for (r1, a1, a2), (r2, b1, b2) in combinations(conj_rows, 2):
            shared = {COL[a1], COL[a2]} & {COL[b1], COL[b2]}
            if len(shared) != 1:
                continue
            base_col = next(iter(shared))
            roof1 = a2 if COL[a1] == base_col else a1
            roof2 = b2 if COL[b1] == base_col else b1
            targets = sorted(PEER_SET[roof1] & PEER_SET[roof2])
            elims = tuple(
                (t, d) for t in targets if values[t] == 0 and (cands[t] & bit)
            )
            if elims:
                return Step(
                    tech=Tech.SKYSCRAPER,
                    tier=3,
                    eliminations=elims,
                    detail=(
                        f"Skyscraper d={d} r{r1 + 1}/r{r2 + 1} "
                        f"(base c{base_col + 1}, roofs {cell_name(roof1)},{cell_name(roof2)})"
                    ),
                )

        # Col-based skyscrapers (shared row base)
        conj_cols: list[tuple[int, int, int]] = []
        for c in range(9):
            pos = [cell for cell in COLS[c] if values[cell] == 0 and (cands[cell] & bit)]
            if len(pos) == 2:
                conj_cols.append((c, pos[0], pos[1]))

        for (c1, a1, a2), (c2, b1, b2) in combinations(conj_cols, 2):
            shared = {ROW[a1], ROW[a2]} & {ROW[b1], ROW[b2]}
            if len(shared) != 1:
                continue
            base_row = next(iter(shared))
            roof1 = a2 if ROW[a1] == base_row else a1
            roof2 = b2 if ROW[b1] == base_row else b1
            targets = sorted(PEER_SET[roof1] & PEER_SET[roof2])
            elims = tuple(
                (t, d) for t in targets if values[t] == 0 and (cands[t] & bit)
            )
            if elims:
                return Step(
                    tech=Tech.SKYSCRAPER,
                    tier=3,
                    eliminations=elims,
                    detail=(
                        f"Skyscraper d={d} c{c1 + 1}/c{c2 + 1} "
                        f"(base r{base_row + 1}, roofs {cell_name(roof1)},{cell_name(roof2)})"
                    ),
                )

    return None


def find_two_string_kite(board: Board) -> Step | None:
    """Row conjugate pair + col conjugate pair on digit d meeting in a box (no shared cell)."""
    values = board.values
    cands = board.cands

    for d in range(1, 10):
        bit = BIT[d]

        row_pairs: list[tuple[int, int, int]] = []
        for r in range(9):
            pos = [cell for cell in ROWS[r] if values[cell] == 0 and (cands[cell] & bit)]
            if len(pos) == 2:
                row_pairs.append((r, pos[0], pos[1]))

        col_pairs: list[tuple[int, int, int]] = []
        for c in range(9):
            pos = [cell for cell in COLS[c] if values[cell] == 0 and (cands[cell] & bit)]
            if len(pos) == 2:
                col_pairs.append((c, pos[0], pos[1]))

        for r, ra, rb in row_pairs:
            for c, ca, cb in col_pairs:
                # Pairs must not share a cell
                if ra == ca or ra == cb or rb == ca or rb == cb:
                    continue
                for r_in, r_out in ((ra, rb), (rb, ra)):
                    box_r = BOX[r_in]
                    for c_in, c_out in ((ca, cb), (cb, ca)):
                        if box_r != BOX[c_in]:
                            continue
                        targets = sorted(PEER_SET[r_out] & PEER_SET[c_out])
                        elims = tuple(
                            (t, d) for t in targets if values[t] == 0 and (cands[t] & bit)
                        )
                        if elims:
                            return Step(
                                tech=Tech.TWO_STRING_KITE,
                                tier=3,
                                eliminations=elims,
                                detail=(
                                    f"2-String Kite d={d} r{r + 1}/c{c + 1} "
                                    f"(b{box_r + 1}: {cell_name(r_in)},{cell_name(c_in)}; "
                                    f"ends {cell_name(r_out)},{cell_name(c_out)})"
                                ),
                            )

    return None


def find_empty_rectangle(board: Board) -> Step | None:
    """Box Empty Rectangle pattern linked to a conjugate pair in an external row/col."""
    values = board.values
    cands = board.cands

    for d in range(1, 10):
        bit = BIT[d]

        row_pairs: list[tuple[int, int, int]] = []
        for r in range(9):
            pos = [cell for cell in ROWS[r] if values[cell] == 0 and (cands[cell] & bit)]
            if len(pos) == 2:
                row_pairs.append((r, pos[0], pos[1]))

        col_pairs: list[tuple[int, int, int]] = []
        for c in range(9):
            pos = [cell for cell in COLS[c] if values[cell] == 0 and (cands[cell] & bit)]
            if len(pos) == 2:
                col_pairs.append((c, pos[0], pos[1]))

        for b in range(9):
            box_pos = [cell for cell in BOXES[b] if values[cell] == 0 and (cands[cell] & bit)]
            if len(box_pos) < 2:
                continue

            for er_row_u in BOX_ROWS[b]:
                er_row = er_row_u
                for er_col_u in BOX_COLS[b]:
                    er_col = er_col_u - 9

                    # All occurrences of d in box b must lie on er_row U er_col,
                    # with at least one cell strictly on each arm (not a pointing line).
                    has_row_arm = False
                    has_col_arm = False
                    valid_er = True
                    for cell in box_pos:
                        on_r = ROW[cell] == er_row
                        on_c = COL[cell] == er_col
                        if not (on_r or on_c):
                            valid_er = False
                            break
                        if on_r and not on_c:
                            has_row_arm = True
                        elif on_c and not on_r:
                            has_col_arm = True
                    if not (valid_er and has_row_arm and has_col_arm):
                        continue

                    # Row conjugate pairs outside box b
                    for pr, p0, p1 in row_pairs:
                        if pr == er_row or BOX[p0] == b or BOX[p1] == b:
                            continue
                        for p_in, p_out in ((p0, p1), (p1, p0)):
                            if COL[p_in] != er_col:
                                continue
                            target = er_row * 9 + COL[p_out]
                            if (
                                BOX[target] != b
                                and values[target] == 0
                                and (cands[target] & bit)
                            ):
                                return Step(
                                    tech=Tech.EMPTY_RECTANGLE,
                                    tier=3,
                                    eliminations=((target, d),),
                                    detail=(
                                        f"Empty Rectangle d={d} b{b + 1} "
                                        f"(r{er_row + 1},c{er_col + 1}) + "
                                        f"r{pr + 1} ({cell_name(p0)},{cell_name(p1)})"
                                    ),
                                )

                    # Col conjugate pairs outside box b
                    for pc, p0, p1 in col_pairs:
                        if pc == er_col or BOX[p0] == b or BOX[p1] == b:
                            continue
                        for p_in, p_out in ((p0, p1), (p1, p0)):
                            if ROW[p_in] != er_row:
                                continue
                            target = ROW[p_out] * 9 + er_col
                            if (
                                BOX[target] != b
                                and values[target] == 0
                                and (cands[target] & bit)
                            ):
                                return Step(
                                    tech=Tech.EMPTY_RECTANGLE,
                                    tier=3,
                                    eliminations=((target, d),),
                                    detail=(
                                        f"Empty Rectangle d={d} b{b + 1} "
                                        f"(r{er_row + 1},c{er_col + 1}) + "
                                        f"c{pc + 1} ({cell_name(p0)},{cell_name(p1)})"
                                    ),
                                )

    return None


# ---------------------------------------------------------------------------
# Wings (XY-Wing, W-Wing, XYZ-Wing)
# ---------------------------------------------------------------------------


def find_xy_wing(board: Board) -> Step | None:
    """Pivot {x,y} seeing wing1 {x,z} and wing2 {y,z}; eliminate z from common peers of wings."""
    values = board.values
    cands = board.cands

    for pivot in range(N):
        if values[pivot] != 0 or POPCOUNT[cands[pivot]] != 2:
            continue
        mp = cands[pivot]
        biv_peers = [
            c for c in PEERS[pivot] if values[c] == 0 and POPCOUNT[cands[c]] == 2
        ]
        if len(biv_peers) < 2:
            continue

        for w1, w2 in combinations(biv_peers, 2):
            m1 = cands[w1]
            m2 = cands[w2]
            if m1 == m2 or m1 == mp or m2 == mp:
                continue
            if POPCOUNT[mp | m1 | m2] != 3:
                continue
            z_mask = m1 & m2
            if POPCOUNT[z_mask] != 1 or (z_mask & mp) != 0:
                continue

            z = LSB_DIGIT[z_mask]
            targets = sorted(PEER_SET[w1] & PEER_SET[w2])
            elims = tuple(
                (t, z) for t in targets if values[t] == 0 and (cands[t] & z_mask)
            )
            if elims:
                return Step(
                    tech=Tech.XY_WING,
                    tier=3,
                    eliminations=elims,
                    detail=(
                        f"XY-Wing z={z} pivot {cell_name(pivot)} "
                        f"wings {cell_name(w1)},{cell_name(w2)}"
                    ),
                )

    return None


def find_w_wing(board: Board) -> Step | None:
    """Two non-peering identical bivalue cells {a,b} linked by a strong link on a or b."""
    values = board.values
    cands = board.cands

    biv_cells = [c for c in range(N) if values[c] == 0 and POPCOUNT[cands[c]] == 2]
    if len(biv_cells) < 2:
        return None

    # Precompute conjugate pairs per digit across units 0..26
    conj_by_digit: dict[int, list[tuple[int, int, int]]] = {}
    for d in range(1, 10):
        bit = BIT[d]
        pairs: list[tuple[int, int, int]] = []
        for u in range(27):
            pos = [c for c in UNITS[u] if values[c] == 0 and (cands[c] & bit)]
            if len(pos) == 2:
                pairs.append((u, pos[0], pos[1]))
        conj_by_digit[d] = pairs

    for c1, c2 in combinations(biv_cells, 2):
        m = cands[c1]
        if cands[c2] != m or c2 in PEER_SET[c1]:
            continue
        common_peers = sorted(PEER_SET[c1] & PEER_SET[c2])
        if not common_peers:
            continue

        a, b = DIGITS_OF[m]
        for link_d, elim_d in ((a, b), (b, a)):
            elim_bit = BIT[elim_d]
            elims = tuple(
                (t, elim_d)
                for t in common_peers
                if values[t] == 0 and (cands[t] & elim_bit)
            )
            if not elims:
                continue

            for u, p1, p2 in conj_by_digit[link_d]:
                if p1 == c1 or p1 == c2 or p2 == c1 or p2 == c2:
                    continue
                if (p1 in PEER_SET[c1] and p2 in PEER_SET[c2]) or (
                    p2 in PEER_SET[c1] and p1 in PEER_SET[c2]
                ):
                    return Step(
                        tech=Tech.W_WING,
                        tier=3,
                        eliminations=elims,
                        detail=(
                            f"W-Wing {{{a},{b}}} ({cell_name(c1)},{cell_name(c2)}) "
                            f"linked on {link_d} in {UNIT_NAMES[u]} "
                            f"({cell_name(p1)},{cell_name(p2)}) -> elim {elim_d}"
                        ),
                    )

    return None


def find_xyz_wing(board: Board) -> Step | None:
    """Pivot {x,y,z} seeing {x,z} and {y,z}; eliminate z from common peers of all 3."""
    values = board.values
    cands = board.cands

    for pivot in range(N):
        if values[pivot] != 0 or POPCOUNT[cands[pivot]] != 3:
            continue
        mp = cands[pivot]
        sub_biv = [
            c
            for c in PEERS[pivot]
            if values[c] == 0 and POPCOUNT[cands[c]] == 2 and (cands[c] & mp) == cands[c]
        ]
        if len(sub_biv) < 2:
            continue

        for w1, w2 in combinations(sub_biv, 2):
            m1 = cands[w1]
            m2 = cands[w2]
            if m1 == m2:
                continue
            z_mask = m1 & m2
            z = LSB_DIGIT[z_mask]
            targets = sorted(PEER_SET[pivot] & PEER_SET[w1] & PEER_SET[w2])
            elims = tuple(
                (t, z) for t in targets if values[t] == 0 and (cands[t] & z_mask)
            )
            if elims:
                return Step(
                    tech=Tech.XYZ_WING,
                    tier=3,
                    eliminations=elims,
                    detail=(
                        f"XYZ-Wing z={z} pivot {cell_name(pivot)} "
                        f"wings {cell_name(w1)},{cell_name(w2)}"
                    ),
                )

    return None


# ---------------------------------------------------------------------------
# Unique Rectangles (Types 1, 2, 4 — gated by config.allow_uniqueness)
# ---------------------------------------------------------------------------


def _find_ur_type1(board: Board) -> Step | None:
    values = board.values
    cands = board.cands
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        common = cands[q0] & cands[q1] & cands[q2] & cands[q3]
        if POPCOUNT[common] < 2:
            continue
        for a, b in combinations(DIGITS_OF[common], 2):
            pair_mask = BIT[a] | BIT[b]
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) == 1:
                r = roof[0]
                return Step(
                    tech=Tech.UNIQUE_RECTANGLE,
                    tier=3,
                    eliminations=((r, a), (r, b)),
                    detail=(
                        f"UR Type 1 {{{a},{b}}} "
                        f"({','.join(cell_name(q) for q in rect)}) roof {cell_name(r)}"
                    ),
                )
    return None


def _find_ur_type2(board: Board) -> Step | None:
    values = board.values
    cands = board.cands
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        common = cands[q0] & cands[q1] & cands[q2] & cands[q3]
        if POPCOUNT[common] < 2:
            continue
        for a, b in combinations(DIGITS_OF[common], 2):
            pair_mask = BIT[a] | BIT[b]
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) != 2:
                continue
            r_a, r_b = roof
            if r_b not in PEER_SET[r_a]:
                continue
            extra_a = cands[r_a] & (ALL ^ pair_mask)
            extra_b = cands[r_b] & (ALL ^ pair_mask)
            if extra_a == extra_b and POPCOUNT[extra_a] == 1:
                x = LSB_DIGIT[extra_a]
                targets = sorted(PEER_SET[r_a] & PEER_SET[r_b])
                elims = tuple(
                    (t, x) for t in targets if values[t] == 0 and (cands[t] & extra_a)
                )
                if elims:
                    return Step(
                        tech=Tech.UNIQUE_RECTANGLE,
                        tier=3,
                        eliminations=elims,
                        detail=(
                            f"UR Type 2 {{{a},{b}}}+{{{x}}} "
                            f"({','.join(cell_name(q) for q in rect)}) "
                            f"roofs {cell_name(r_a)},{cell_name(r_b)}"
                        ),
                    )
    return None


def _find_ur_type4(board: Board) -> Step | None:
    """UR Type 4 scanning shared units of {rA, rB} in ascending canonical order (0..26)."""
    values = board.values
    cands = board.cands
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        common = cands[q0] & cands[q1] & cands[q2] & cands[q3]
        if POPCOUNT[common] < 2:
            continue
        for a, b in combinations(DIGITS_OF[common], 2):
            pair_mask = BIT[a] | BIT[b]
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) != 2:
                continue
            r_a, r_b = roof  # r_a < r_b (rect is strictly ascending)
            if r_b not in PEER_SET[r_a]:
                continue
            # CELL_UNITS[c] is (row_u, 9+col_u, 18+box_u), strictly ascending 0..26
            shared_units = [u for u in CELL_UNITS[r_a] if u in CELL_UNITS[r_b]]
            for u in shared_units:
                unit = UNITS[u]
                for strong_d, elim_d in ((a, b), (b, a)):
                    s_bit = BIT[strong_d]
                    if all(
                        c == r_a
                        or c == r_b
                        or values[c] != 0
                        or (cands[c] & s_bit) == 0
                        for c in unit
                    ):
                        return Step(
                            tech=Tech.UNIQUE_RECTANGLE,
                            tier=3,
                            eliminations=((r_a, elim_d), (r_b, elim_d)),
                            detail=(
                                f"UR Type 4 {{{a},{b}}} strong {strong_d} in {UNIT_NAMES[u]} "
                                f"({','.join(cell_name(q) for q in rect)}) "
                                f"roofs {cell_name(r_a)},{cell_name(r_b)} -> elim {elim_d}"
                            ),
                        )
    return None


def find_unique_rectangle(board: Board) -> Step | None:
    """Detect Unique Rectangle Types 1 -> 2 -> 4."""
    return _find_ur_type1(board) or _find_ur_type2(board) or _find_ur_type4(board)


# ---------------------------------------------------------------------------
# Quads (reusing tier2.py subset detectors with tier=3, Tech.*_QUAD)
# ---------------------------------------------------------------------------

find_naked_quad: Detector = partial(find_naked_subset, k=4)
find_hidden_quad: Detector = partial(find_hidden_subset, k=4)


# ---------------------------------------------------------------------------
# Finalized Tier 3 Human-Cognitive SCAN_ORDER
# ---------------------------------------------------------------------------

TIER3_DETECTORS: tuple[Detector, ...] = (
    find_x_wing,
    find_skyscraper,
    find_two_string_kite,
    find_empty_rectangle,
    find_xy_wing,
    find_w_wing,
    find_xyz_wing,
    find_swordfish,
    find_unique_rectangle,
    find_naked_quad,
    find_hidden_quad,
)


def tier3_detectors(config: ScorerConfig) -> tuple[Detector, ...]:
    """Return canonical Tier 3 detector sequence for the given config."""
    if config.allow_uniqueness:
        return TIER3_DETECTORS
    return tuple(d for d in TIER3_DETECTORS if d is not find_unique_rectangle)

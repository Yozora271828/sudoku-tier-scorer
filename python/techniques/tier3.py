"""Tier 3 (Fixed Cross-Unit Patterns) detectors.

Finalized human-cognitive canonical scan order (Design.md §4):
  1. X_WING            (bit 13)
  2. SKYSCRAPER        (bit 12)
  3. TWO_STRING_KITE   (bit 14)
  4. EMPTY_RECTANGLE   (bit 15)
  5. XY_WING           (bit 17)
  6. W_WING            (bit 16)
  7. XYZ_WING          (bit 19)
  8. SWORDFISH         (bit 18)
  9. FINNED_X_WING     (bit 20 — Finned/Sashimi X-Wing)
 10. FINNED_SWORDFISH  (bit 20 — Finned/Sashimi Swordfish, shares bit 20)
 11. JELLYFISH         (bit 21 — 4x4 basic fish)
 12. BUG_PLUS_ONE      (bit  9 — BUG+1 direct placement, shares bit 9; gated by allow_uniqueness)
 13. UNIQUE_RECTANGLE  (bit  9 — UR Types 1-6, Hidden UR, 6-Cell Unique Loop; gated by allow_uniqueness)
 14. WXYZ_WING         (bit 19 — pivot-based 4-cell bent wing, shares bit 19 with XYZ-Wing)
 15. NAKED_QUAD        (bit 10 — reuses find_naked_subset(k=4), tier=3, single-unit scope)
 16. HIDDEN_QUAD       (bit 11 — reuses find_hidden_subset(k=4), tier=3)
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from itertools import combinations

from board import Board
from defs import ScorerConfig, Step, Tech
from tables import (
    ALL,
    ALL_CELLS_MASK,
    BIT,
    BOX,
    BOX_COLS,
    BOX_ROWS,
    BOXES,
    CELL_BIT,
    CELL_UNITS,
    COL,
    COLS,
    DIGITS_OF,
    LSB_DIGIT,
    N,
    PEER_MASK,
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


def _iter_cells_in_mask(mask: int):
    """Yield cell indices 0..80 set in an 81-bit integer mask in ascending order."""
    while mask:
        lsb = mask & -mask
        yield lsb.bit_length() - 1
        mask ^= lsb


# ---------------------------------------------------------------------------
# Fish (X-Wing, Swordfish, Jellyfish, Finned/Sashimi X-Wing & Swordfish)
# ---------------------------------------------------------------------------

# 9-bit stack column masks (also serve as band row masks in col-based orientation)
_STACK_COL_MASKS: tuple[int, int, int] = (
    0b000_000_111,
    0b000_111_000,
    0b111_000_000,
)


def _basic_fish(board: Board, size: int) -> Step | None:
    """Detect basic size x size fish (size=2 X-Wing, size=3 Swordfish, size=4 Jellyfish)."""
    if size == 2:
        tech, label = Tech.X_WING, "X-Wing"
    elif size == 3:
        tech, label = Tech.SWORDFISH, "Swordfish"
    elif size == 4:
        tech, label = Tech.JELLYFISH, "Jellyfish"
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


def find_jellyfish(board: Board) -> Step | None:
    """Detect 4x4 basic fish (rows->cols, then cols->rows)."""
    return _basic_fish(board, size=4)


def _finned_fish(board: Board, size: int) -> Step | None:
    """Detect standard single-fin-line Finned/Sashimi X-Wing (size=2) or Swordfish (size=3).

    C++20 parity scope: covers single-fin-line Finned and Sashimi fish whose fins lie
    in a single box (excluding rare multi-fin-line same-box fish). Both sizes emit
    Tech.FINNED_X_WING (bit 20) and are distinguished in Step.detail.
    """
    if size == 2:
        base_label = "X-Wing"
    elif size == 3:
        base_label = "Swordfish"
    else:
        raise ValueError(f"Unsupported finned fish size: {size}")

    values = board.values
    cands = board.cands

    for d in range(1, 10):
        bit = BIT[d]

        # Row-based finned/sashimi fish (rows -> cols)
        row_mask = [0] * 9
        row_cnt = [0] * 9
        active_rows: list[int] = []
        for r in range(9):
            cm = 0
            base_cell = r * 9
            for c in range(9):
                cell = base_cell + c
                if values[cell] == 0 and (cands[cell] & bit):
                    cm |= 1 << c
            cnt = POPCOUNT[cm]
            row_mask[r] = cm
            row_cnt[r] = cnt
            if cnt >= 2:
                active_rows.append(r)

        if len(active_rows) >= size:
            for rows in combinations(active_rows, size):
                row_set = set(rows)
                for r_fin in rows:
                    clean_ok = True
                    base_mask = 0
                    for rc in rows:
                        if rc == r_fin:
                            continue
                        if row_cnt[rc] > size:
                            clean_ok = False
                            break
                        base_mask |= row_mask[rc]
                    if not clean_ok or POPCOUNT[base_mask] != size:
                        continue

                    rf_mask = row_mask[r_fin]
                    fin_mask = rf_mask & ~base_mask
                    if fin_mask == 0:
                        continue
                    overlap = rf_mask & base_mask
                    if overlap == 0:
                        continue

                    # Confirm all fins lie in a single stack s in (0, 1, 2)
                    fin_stack = -1
                    for s in range(3):
                        if (fin_mask & _STACK_COL_MASKS[s]) == fin_mask:
                            fin_stack = s
                            break
                    if fin_stack == -1:
                        continue

                    # Zero-side-effect fast filter: skip futile box scans if no cover col meets fin box
                    cover_in_stack = base_mask & _STACK_COL_MASKS[fin_stack]
                    if cover_in_stack == 0:
                        continue

                    fb = (r_fin // 3) * 3 + fin_stack
                    elims: list[tuple[int, int]] = []
                    for cell in BOXES[fb]:
                        if (
                            ROW[cell] not in row_set
                            and ((cover_in_stack >> COL[cell]) & 1)
                            and values[cell] == 0
                            and (cands[cell] & bit)
                        ):
                            elims.append((cell, d))
                    if elims:
                        kind = (
                            "Sashimi"
                            if (overlap & _STACK_COL_MASKS[fin_stack]) != cover_in_stack
                            else "Finned"
                        )
                        rs = ",".join(f"r{r + 1}" for r in rows)
                        cs = ",".join(f"c{c + 1}" for c in range(9) if (base_mask >> c) & 1)
                        fins = ",".join(
                            cell_name(r_fin * 9 + c)
                            for c in range(9)
                            if (fin_mask >> c) & 1
                        )
                        return Step(
                            tech=Tech.FINNED_X_WING,
                            tier=3,
                            eliminations=tuple(elims),
                            detail=f"{kind} {base_label} d={d} [{rs}]->[{cs}] fin=[{fins}]",
                        )

        # Col-based finned/sashimi fish (cols -> rows)
        col_mask = [0] * 9
        col_cnt = [0] * 9
        active_cols: list[int] = []
        for c in range(9):
            rm = 0
            for r in range(9):
                cell = r * 9 + c
                if values[cell] == 0 and (cands[cell] & bit):
                    rm |= 1 << r
            cnt = POPCOUNT[rm]
            col_mask[c] = rm
            col_cnt[c] = cnt
            if cnt >= 2:
                active_cols.append(c)

        if len(active_cols) >= size:
            for cols in combinations(active_cols, size):
                col_set = set(cols)
                for c_fin in cols:
                    clean_ok = True
                    base_mask = 0
                    for cc in cols:
                        if cc == c_fin:
                            continue
                        if col_cnt[cc] > size:
                            clean_ok = False
                            break
                        base_mask |= col_mask[cc]
                    if not clean_ok or POPCOUNT[base_mask] != size:
                        continue

                    cf_mask = col_mask[c_fin]
                    fin_mask = cf_mask & ~base_mask
                    if fin_mask == 0:
                        continue
                    overlap = cf_mask & base_mask
                    if overlap == 0:
                        continue

                    # Confirm all fins lie in a single band b in (0, 1, 2)
                    fin_band = -1
                    for b in range(3):
                        if (fin_mask & _STACK_COL_MASKS[b]) == fin_mask:
                            fin_band = b
                            break
                    if fin_band == -1:
                        continue

                    # Zero-side-effect fast filter: skip futile box scans if no cover row meets fin box
                    cover_in_band = base_mask & _STACK_COL_MASKS[fin_band]
                    if cover_in_band == 0:
                        continue

                    fb = fin_band * 3 + (c_fin // 3)
                    elims = []
                    for cell in BOXES[fb]:
                        if (
                            COL[cell] not in col_set
                            and ((cover_in_band >> ROW[cell]) & 1)
                            and values[cell] == 0
                            and (cands[cell] & bit)
                        ):
                            elims.append((cell, d))
                    if elims:
                        kind = (
                            "Sashimi"
                            if (overlap & _STACK_COL_MASKS[fin_band]) != cover_in_band
                            else "Finned"
                        )
                        cs = ",".join(f"c{c + 1}" for c in cols)
                        rs = ",".join(f"r{r + 1}" for r in range(9) if (base_mask >> r) & 1)
                        fins = ",".join(
                            cell_name(r * 9 + c_fin)
                            for r in range(9)
                            if (fin_mask >> r) & 1
                        )
                        return Step(
                            tech=Tech.FINNED_X_WING,
                            tier=3,
                            eliminations=tuple(elims),
                            detail=f"{kind} {base_label} d={d} [{cs}]->[{rs}] fin=[{fins}]",
                        )

    return None


def find_finned_x_wing(board: Board) -> Step | None:
    """Detect Finned/Sashimi 2x2 X-Wing (emits Tech.FINNED_X_WING, bit 20)."""
    return _finned_fish(board, size=2)


def find_finned_swordfish(board: Board) -> Step | None:
    """Detect Finned/Sashimi 3x3 Swordfish (emits Tech.FINNED_X_WING, bit 20)."""
    return _finned_fish(board, size=3)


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
                    row_arm: list[int] = []
                    col_arm: list[int] = []
                    valid_er = True
                    for cell in box_pos:
                        on_r = ROW[cell] == er_row
                        on_c = COL[cell] == er_col
                        if not (on_r or on_c):
                            valid_er = False
                            break
                        if on_r and not on_c:
                            row_arm.append(cell)
                        elif on_c and not on_r:
                            col_arm.append(cell)
                    if not (valid_er and row_arm and col_arm):
                        continue

                    # Row conjugate pairs outside box b
                    for pr, p0, p1 in row_pairs:
                        if pr == er_row or BOX[p0] == b or BOX[p1] == b:
                            continue
                        for p_in, p_out in ((p0, p1), (p1, p0)):
                            if COL[p_in] != er_col:
                                continue
                            target = er_row * 9 + COL[p_out]
                            if BOX[target] != b:
                                if values[target] == 0 and (cands[target] & bit):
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
                            elif len(row_arm) == 1 and target == row_arm[0]:
                                arm_cell = row_arm[0]
                                elims = tuple(
                                    (c, d)
                                    for c in COLS[COL[p_out]]
                                    if c != arm_cell
                                    and c != p_out
                                    and values[c] == 0
                                    and (cands[c] & bit)
                                )
                                if elims:
                                    return Step(
                                        tech=Tech.EMPTY_RECTANGLE,
                                        tier=3,
                                        eliminations=elims,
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
                            if BOX[target] != b:
                                if values[target] == 0 and (cands[target] & bit):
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
                            elif len(col_arm) == 1 and target == col_arm[0]:
                                arm_cell = col_arm[0]
                                elims = tuple(
                                    (c, d)
                                    for c in ROWS[ROW[p_out]]
                                    if c != arm_cell
                                    and c != p_out
                                    and values[c] == 0
                                    and (cands[c] & bit)
                                )
                                if elims:
                                    return Step(
                                        tech=Tech.EMPTY_RECTANGLE,
                                        tier=3,
                                        eliminations=elims,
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


def find_wxyz_wing(board: Board) -> Step | None:
    """Pivot-based WXYZ-Wing (4 cells, 4 digits, exactly 1 non-restricted digit z; bit 19).

    C++20 parity scope: covers all pivot-based WXYZ-Wings (Types 1-5 where pivot p
    sees all 3 wings w1 < w2 < w3), excluding rare non-pivot 2+2 split bent quads.
    Automatically excludes Naked Quads (0 non-restricted digits).
    """
    values = board.values
    cands = board.cands

    for pivot in range(N):
        if values[pivot] != 0:
            continue
        mp = cands[pivot]
        pc = POPCOUNT[mp]
        if pc < 2 or pc > 4:
            continue

        # PEERS[pivot] is strictly ascending 0..80; lossless pair-union prune
        wings = [
            w
            for w in PEERS[pivot]
            if values[w] == 0
            and 2 <= POPCOUNT[cands[w]] <= 4
            and POPCOUNT[mp | cands[w]] <= 4
        ]
        nw = len(wings)
        if nw < 3:
            continue

        p_bit = CELL_BIT[pivot]
        for i in range(nw - 2):
            w1 = wings[i]
            m01 = mp | cands[w1]
            b1 = CELL_BIT[w1]
            for j in range(i + 1, nw - 1):
                w2 = wings[j]
                m012 = m01 | cands[w2]
                if POPCOUNT[m012] > 4:
                    continue
                b2 = CELL_BIT[w2]
                for k in range(j + 1, nw):
                    w3 = wings[k]
                    u_mask = m012 | cands[w3]
                    if POPCOUNT[u_mask] != 4:
                        continue

                    quad = (pivot, w1, w2, w3)
                    non_res_d = 0
                    z_mask = 0
                    for d in DIGITS_OF[u_mask]:
                        d_bit = BIT[d]
                        d_cells = 0
                        for c in quad:
                            if cands[c] & d_bit:
                                d_cells |= CELL_BIT[c]
                        # Branchless bitmask pairwise peerhood check
                        is_non_res = False
                        for c in quad:
                            if (d_cells & CELL_BIT[c]) and (
                                d_cells & ~PEER_MASK[c] & ~CELL_BIT[c]
                            ) != 0:
                                is_non_res = True
                                break
                        if is_non_res:
                            if non_res_d != 0:
                                non_res_d = -1
                                break
                            non_res_d = d
                            z_mask = d_cells

                    if non_res_d < 0:
                        continue

                    quad_mask = p_bit | b1 | b2 | CELL_BIT[w3]
                    if non_res_d == 0:
                        # Locked (Type-0) WXYZ-Wing: all 4 digits restricted, but exclude
                        # single-unit Naked Quads (handled by find_naked_quad).
                        if (
                            ROW[pivot] == ROW[w1] == ROW[w2] == ROW[w3]
                            or COL[pivot] == COL[w1] == COL[w2] == COL[w3]
                            or BOX[pivot] == BOX[w1] == BOX[w2] == BOX[w3]
                        ):
                            continue
                        locked_elims: list[tuple[int, int]] = []
                        for d in DIGITS_OF[u_mask]:
                            d_bit = BIT[d]
                            target_mask = ALL_CELLS_MASK
                            for c in quad:
                                if cands[c] & d_bit:
                                    target_mask &= PEER_MASK[c]
                            target_mask &= ~quad_mask
                            if target_mask:
                                for t in _iter_cells_in_mask(target_mask):
                                    if values[t] == 0 and (cands[t] & d_bit):
                                        locked_elims.append((t, d))
                        if locked_elims:
                            locked_elims.sort()
                            return Step(
                                tech=Tech.XYZ_WING,
                                tier=3,
                                eliminations=tuple(locked_elims),
                                detail=(
                                    f"Locked WXYZ-Wing pivot {cell_name(pivot)} "
                                    f"wings {cell_name(w1)},{cell_name(w2)},{cell_name(w3)}"
                                ),
                            )
                        continue

                    z = non_res_d
                    z_bit = BIT[z]
                    target_mask = ALL_CELLS_MASK
                    for c in quad:
                        if z_mask & CELL_BIT[c]:
                            target_mask &= PEER_MASK[c]
                    target_mask &= ~quad_mask
                    if not target_mask:
                        continue

                    elims = tuple(
                        (t, z)
                        for t in _iter_cells_in_mask(target_mask)
                        if values[t] == 0 and (cands[t] & z_bit)
                    )
                    if elims:
                        return Step(
                            tech=Tech.XYZ_WING,
                            tier=3,
                            eliminations=elims,
                            detail=(
                                f"WXYZ-Wing z={z} pivot {cell_name(pivot)} "
                                f"wings {cell_name(w1)},{cell_name(w2)},{cell_name(w3)}"
                            ),
                        )

    return None


# ---------------------------------------------------------------------------
# BUG+1 (Bivalue Universal Grave + 1, bit 9, gated by allow_uniqueness)
# ---------------------------------------------------------------------------


def find_bug_plus_one(board: Board) -> Step | None:
    """Detect BUG+1 (Bivalue Universal Grave + 1, bit 9, gated by allow_uniqueness).

    Verifies the exact pure-BUG invariant via per-unit 9-bit occurrence bitmasks:
      - Every empty cell has 2 candidates except exactly one trivalue cell p.
      - Every unplaced digit appears twice in every unit not containing p.
      - In all 3 units of p (row, col, box), the exact same digit d* in cands[p]
        appears 3 times while all other unplaced digits appear twice.
    Returns a direct placement Step(placements=((p, d*),)) per Design.md §2.3 (4).
    """
    values = board.values
    cands = board.cands

    trivalue = -1
    for c in range(N):
        if values[c] != 0:
            continue
        pc = POPCOUNT[cands[c]]
        if pc == 2:
            continue
        if pc == 3 and trivalue == -1:
            trivalue = c
            continue
        return None

    if trivalue == -1:
        return None

    p_row, p_col, p_box = CELL_UNITS[trivalue]
    d_star_bit = 0

    for u in range(27):
        placed = 0
        seen1 = 0
        seen2 = 0
        seen3 = 0
        seen4 = 0
        for c in UNITS[u]:
            v = values[c]
            if v != 0:
                v_bit = BIT[v]
                if placed & v_bit:
                    return None
                placed |= v_bit
            else:
                m = cands[c]
                seen4 |= seen3 & m
                seen3 |= seen2 & m
                seen2 |= seen1 & m
                seen1 |= m

        unplaced = ALL ^ placed
        if seen4 != 0 or seen1 != unplaced or seen2 != unplaced:
            return None

        if u == p_row or u == p_col or u == p_box:
            if POPCOUNT[seen3] != 1:
                return None
            if d_star_bit == 0:
                d_star_bit = seen3
            elif d_star_bit != seen3:
                return None
        elif seen3 != 0:
            return None

    if d_star_bit == 0 or (cands[trivalue] & d_star_bit) == 0:
        return None

    d_star = LSB_DIGIT[d_star_bit]
    return Step(
        tech=Tech.UNIQUE_RECTANGLE,
        tier=3,
        placements=((trivalue, d_star),),
        detail=f"BUG+1 {cell_name(trivalue)}={d_star}",
    )


# ---------------------------------------------------------------------------
# Unique Rectangles (Types 1-6, Hidden UR) & 6-Cell Unique Loop (bit 9)
# ---------------------------------------------------------------------------


def _unit_placed_masks(values: list[int]) -> list[int]:
    """Return 9-bit placed-digit bitmask for each of the 27 units."""
    placed = [0] * 27
    for u in range(27):
        m = 0
        for c in UNITS[u]:
            v = values[c]
            if v != 0:
                m |= BIT[v]
        placed[u] = m
    return placed


def _rect_pair_candidates(
    rect: tuple[int, int, int, int],
    cands: list[int],
    unit_placed: list[int],
) -> list[tuple[int, int, int]]:
    """Return sorted (a, b, pair_mask) backed by >=1 bivalue floor in rect whose
    digits {a, b} are not placed in any of the rectangle's 6 units."""
    q0, q1, q2, q3 = rect
    seen_masks: set[int] = set()
    for q in rect:
        m = cands[q]
        if POPCOUNT[m] == 2:
            seen_masks.add(m)
    if not seen_masks:
        return []
    rect_placed = (
        unit_placed[ROW[q0]]
        | unit_placed[ROW[q2]]
        | unit_placed[9 + COL[q0]]
        | unit_placed[9 + COL[q1]]
        | unit_placed[18 + BOX[q0]]
        | unit_placed[18 + BOX[q3]]
    )
    out: list[tuple[int, int, int]] = []
    for pair_mask in seen_masks:
        if rect_placed & pair_mask:
            continue
        a, b = DIGITS_OF[pair_mask]
        out.append((a, b, pair_mask))
    out.sort()
    return out


def _find_ur_type1(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) == 1:
                r = roof[0]
                hit = cands[r] & pair_mask
                if hit:
                    elims = tuple((r, d) for d in DIGITS_OF[hit])
                    return Step(
                        tech=Tech.UNIQUE_RECTANGLE,
                        tier=3,
                        eliminations=elims,
                        detail=(
                            f"UR Type 1 {{{a},{b}}} "
                            f"({','.join(cell_name(q) for q in rect)}) roof {cell_name(r)}"
                        ),
                    )
    return None


def _find_ur_type2(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) != 2:
                continue
            r_a, r_b = roof
            if r_b not in PEER_SET[r_a]:
                continue
            if (cands[r_a] & pair_mask) == 0 or (cands[r_b] & pair_mask) == 0:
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


def _find_ur_type3(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    """UR Type 3 (Naked Pair/Triple/Quad roof subset) over shared units in canonical order (0..26)."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) != 2:
                continue
            r_a, r_b = roof  # r_a < r_b (rect is strictly ascending)
            if r_b not in PEER_SET[r_a]:
                continue
            if (cands[r_a] & pair_mask) == 0 or (cands[r_b] & pair_mask) == 0:
                continue
            union_extra = (cands[r_a] | cands[r_b]) & (ALL ^ pair_mask)
            n_extra = POPCOUNT[union_extra]
            if n_extra == 0 or n_extra > 4:
                continue

            shared_units = [u for u in CELL_UNITS[r_a] if u in CELL_UNITS[r_b]]
            for u in shared_units:
                unit = UNITS[u]
                for m in (1, 2, 3):
                    k = m + 1
                    if n_extra > k:
                        continue
                    eligible = [
                        p
                        for p in unit
                        if values[p] == 0
                        and p != r_a
                        and p != r_b
                        and (cands[p] & pair_mask) == 0
                        and POPCOUNT[union_extra | cands[p]] <= k
                    ]
                    if len(eligible) < m:
                        continue
                    for partners in combinations(eligible, m):
                        subset_mask = union_extra
                        for p in partners:
                            subset_mask |= cands[p]
                        if POPCOUNT[subset_mask] != k:
                            continue
                        partner_set = set(partners)
                        elims: list[tuple[int, int]] = []
                        for t in unit:
                            if (
                                values[t] == 0
                                and t != r_a
                                and t != r_b
                                and t not in partner_set
                            ):
                                hit = cands[t] & subset_mask
                                if hit:
                                    for d in DIGITS_OF[hit]:
                                        elims.append((t, d))
                        if elims:
                            p_str = ",".join(cell_name(p) for p in partners)
                            d_str = ",".join(str(d) for d in DIGITS_OF[subset_mask])
                            return Step(
                                tech=Tech.UNIQUE_RECTANGLE,
                                tier=3,
                                eliminations=tuple(elims),
                                detail=(
                                    f"UR Type 3 {{{a},{b}}} subset={{{d_str}}} in {UNIT_NAMES[u]} "
                                    f"({','.join(cell_name(q) for q in rect)}) "
                                    f"roofs {cell_name(r_a)},{cell_name(r_b)} partners=[{p_str}]"
                                ),
                            )
    return None


def _find_ur_type4(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    """UR Type 4 scanning shared units of {rA, rB} in ascending canonical order (0..26)."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            roof = [q for q in rect if cands[q] != pair_mask]
            if len(roof) != 2:
                continue
            r_a, r_b = roof  # r_a < r_b (rect is strictly ascending)
            if r_b not in PEER_SET[r_a]:
                continue
            if (cands[r_a] & pair_mask) == 0 or (cands[r_b] & pair_mask) == 0:
                continue
            # CELL_UNITS[c] is (row_u, 9+col_u, 18+box_u), strictly ascending 0..26
            shared_units = [u for u in CELL_UNITS[r_a] if u in CELL_UNITS[r_b]]
            for u in shared_units:
                unit = UNITS[u]
                for strong_d, elim_d in ((a, b), (b, a)):
                    s_bit = BIT[strong_d]
                    if (cands[r_a] & s_bit) == 0 or (cands[r_b] & s_bit) == 0:
                        continue
                    e_bit = BIT[elim_d]
                    elims = tuple(
                        (r, elim_d) for r in (r_a, r_b) if cands[r] & e_bit
                    )
                    if not elims:
                        continue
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
                            eliminations=elims,
                            detail=(
                                f"UR Type 4 {{{a},{b}}} strong {strong_d} in {UNIT_NAMES[u]} "
                                f"({','.join(cell_name(q) for q in rect)}) "
                                f"roofs {cell_name(r_a)},{cell_name(r_b)} -> elim {elim_d}"
                            ),
                        )
    return None


def _find_ur_type5(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    """UR Type 5 (diagonal 2-roof or 3-roof sharing a single extra digit x)."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        rect_mask = CELL_BIT[q0] | CELL_BIT[q1] | CELL_BIT[q2] | CELL_BIT[q3]
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            roof = [q for q in rect if cands[q] != pair_mask]
            n_roof = len(roof)
            if n_roof not in (2, 3):
                continue
            # Adjacent 2-roof pairs are covered by Type 2
            if n_roof == 2 and roof[1] in PEER_SET[roof[0]]:
                continue
            if any((cands[r] & pair_mask) == 0 for r in roof):
                continue
            extra0 = cands[roof[0]] & (ALL ^ pair_mask)
            if POPCOUNT[extra0] != 1:
                continue
            if any((cands[r] & (ALL ^ pair_mask)) != extra0 for r in roof[1:]):
                continue

            x = LSB_DIGIT[extra0]
            target_mask = ALL_CELLS_MASK
            for r in roof:
                target_mask &= PEER_MASK[r]
            target_mask &= ~rect_mask
            if not target_mask:
                continue

            elims = tuple(
                (t, x)
                for t in _iter_cells_in_mask(target_mask)
                if values[t] == 0 and (cands[t] & extra0)
            )
            if elims:
                return Step(
                    tech=Tech.UNIQUE_RECTANGLE,
                    tier=3,
                    eliminations=elims,
                    detail=(
                        f"UR Type 5 {{{a},{b}}}+{{{x}}} "
                        f"({','.join(cell_name(q) for q in rect)}) "
                        f"roofs {','.join(cell_name(r) for r in roof)}"
                    ),
                )
    return None


def _find_ur_type6(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    """UR Type 6 (2 diagonal floors, 2 diagonal roofs; strong links on parallel rows then cols)."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        r1, r2 = ROW[q0], ROW[q2]
        c1, c2 = COL[q0], COL[q1]
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            f0 = cands[q0] == pair_mask
            f1 = cands[q1] == pair_mask
            f2 = cands[q2] == pair_mask
            f3 = cands[q3] == pair_mask
            if f0 and f3 and not f1 and not f2:
                roofs = (q1, q2)
            elif f1 and f2 and not f0 and not f3:
                roofs = (q0, q3)
            else:
                continue
            if (cands[roofs[0]] & pair_mask) == 0 or (cands[roofs[1]] & pair_mask) == 0:
                continue

            # Locked canonical inner order: d_strong in (a, b) -> parallel rows (r1, r2) -> parallel cols (c1, c2)
            for d_strong in (a, b):
                s_bit = BIT[d_strong]
                if (cands[roofs[0]] & s_bit) == 0 or (cands[roofs[1]] & s_bit) == 0:
                    continue
                elims = ((roofs[0], d_strong), (roofs[1], d_strong))
                if all(
                    c == q0 or c == q1 or values[c] != 0 or (cands[c] & s_bit) == 0
                    for c in ROWS[r1]
                ) and all(
                    c == q2 or c == q3 or values[c] != 0 or (cands[c] & s_bit) == 0
                    for c in ROWS[r2]
                ):
                    return Step(
                        tech=Tech.UNIQUE_RECTANGLE,
                        tier=3,
                        eliminations=elims,
                        detail=(
                            f"UR Type 6 {{{a},{b}}} strong {d_strong} in r{r1 + 1},r{r2 + 1} "
                            f"({','.join(cell_name(q) for q in rect)}) "
                            f"roofs {cell_name(roofs[0])},{cell_name(roofs[1])} -> elim {d_strong}"
                        ),
                    )
                if all(
                    c == q0 or c == q2 or values[c] != 0 or (cands[c] & s_bit) == 0
                    for c in COLS[c1]
                ) and all(
                    c == q1 or c == q3 or values[c] != 0 or (cands[c] & s_bit) == 0
                    for c in COLS[c2]
                ):
                    return Step(
                        tech=Tech.UNIQUE_RECTANGLE,
                        tier=3,
                        eliminations=elims,
                        detail=(
                            f"UR Type 6 {{{a},{b}}} strong {d_strong} in c{c1 + 1},c{c2 + 1} "
                            f"({','.join(cell_name(q) for q in rect)}) "
                            f"roofs {cell_name(roofs[0])},{cell_name(roofs[1])} -> elim {d_strong}"
                        ),
                    )
    return None


def _find_hidden_ur(board: Board, unit_placed: list[int] | None = None) -> Step | None:
    """Hidden UR (1+ bivalue floor, orthogonal row+col strong links at diagonal opposite)."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)
    for rect in UR_RECTS:
        q0, q1, q2, q3 = rect
        if values[q0] or values[q1] or values[q2] or values[q3]:
            continue
        for a, b, pair_mask in _rect_pair_candidates(rect, cands, placed):
            for f_idx in range(4):
                if cands[rect[f_idx]] != pair_mask:
                    continue
                opp_idx = 3 - f_idx
                opp = rect[opp_idx]
                adj_r = rect[opp_idx ^ 1]
                adj_c = rect[opp_idx ^ 2]
                row_u = ROWS[ROW[opp]]
                col_u = COLS[COL[opp]]
                for keep_d, elim_d in ((a, b), (b, a)):
                    if (cands[opp] & BIT[elim_d]) == 0:
                        continue
                    k_bit = BIT[keep_d]
                    if (cands[adj_r] & k_bit) == 0 or (cands[adj_c] & k_bit) == 0:
                        continue
                    if all(
                        c == opp or c == adj_r or values[c] != 0 or (cands[c] & k_bit) == 0
                        for c in row_u
                    ) and all(
                        c == opp or c == adj_c or values[c] != 0 or (cands[c] & k_bit) == 0
                        for c in col_u
                    ):
                        return Step(
                            tech=Tech.UNIQUE_RECTANGLE,
                            tier=3,
                            eliminations=((opp, elim_d),),
                            detail=(
                                f"Hidden UR {{{a},{b}}} floor {cell_name(rect[f_idx])} "
                                f"strong {keep_d} at {cell_name(opp)} "
                                f"({','.join(cell_name(q) for q in rect)}) -> elim {elim_d}"
                            ),
                        )
    return None


def _find_unique_loop_6(
    board: Board, unit_placed: list[int] | None = None
) -> Step | None:
    """6-cell Unique Loop (Types 1 -> 2 -> 3 -> 4) with strict <= 1 color per unit invariant."""
    values = board.values
    cands = board.cands
    placed = unit_placed if unit_placed is not None else _unit_placed_masks(values)

    for a in range(1, 9):
        bit_a = BIT[a]
        for b in range(a + 1, 10):
            pair_mask = bit_a | BIT[b]
            n_floors = 0
            for c in range(N):
                if values[c] == 0 and cands[c] == pair_mask:
                    n_floors += 1
            if n_floors < 4:
                continue

            pool = [
                c
                for c in range(N)
                if values[c] == 0
                and (cands[c] & pair_mask) != 0
                and (
                    (
                        placed[CELL_UNITS[c][0]]
                        | placed[CELL_UNITS[c][1]]
                        | placed[CELL_UNITS[c][2]]
                    )
                    & pair_mask
                )
                == 0
            ]
            if len(pool) < 6:
                continue

            is_roof = {c: (cands[c] != pair_mask) for c in pool}
            if sum(1 for c in pool if not is_roof[c]) < 4:
                continue

            # Strictly ascending adjacency lists for deterministic canonical 6-cycle DFS
            adj = {c: [p for p in pool if p in PEER_SET[c]] for c in pool}
            adj_set = {c: frozenset(nbrs) for c, nbrs in adj.items()}

            count_even = [0] * 27
            count_odd = [0] * 27

            for v0 in pool:
                r0 = 1 if is_roof[v0] else 0
                u0_0, u0_1, u0_2 = CELL_UNITS[v0]
                count_even[u0_0] = 1
                count_even[u0_1] = 1
                count_even[u0_2] = 1

                for v1 in adj[v0]:
                    if v1 <= v0:
                        continue
                    r1 = r0 + (1 if is_roof[v1] else 0)
                    if r1 > 2:
                        continue
                    u1_0, u1_1, u1_2 = CELL_UNITS[v1]
                    count_odd[u1_0] = 1
                    count_odd[u1_1] = 1
                    count_odd[u1_2] = 1

                    for v2 in adj[v1]:
                        if v2 <= v0 or v2 == v1:
                            continue
                        u2_0, u2_1, u2_2 = CELL_UNITS[v2]
                        if count_even[u2_0] or count_even[u2_1] or count_even[u2_2]:
                            continue
                        r2 = r1 + (1 if is_roof[v2] else 0)
                        if r2 > 2:
                            continue
                        count_even[u2_0] = 1
                        count_even[u2_1] = 1
                        count_even[u2_2] = 1

                        for v3 in adj[v2]:
                            if v3 <= v0 or v3 == v1 or v3 == v2:
                                continue
                            u3_0, u3_1, u3_2 = CELL_UNITS[v3]
                            if count_odd[u3_0] or count_odd[u3_1] or count_odd[u3_2]:
                                continue
                            r3 = r2 + (1 if is_roof[v3] else 0)
                            if r3 > 2:
                                continue
                            count_odd[u3_0] = 1
                            count_odd[u3_1] = 1
                            count_odd[u3_2] = 1

                            for v4 in adj[v3]:
                                if v4 <= v0 or v4 == v1 or v4 == v2 or v4 == v3:
                                    continue
                                u4_0, u4_1, u4_2 = CELL_UNITS[v4]
                                if count_even[u4_0] or count_even[u4_1] or count_even[u4_2]:
                                    continue
                                r4 = r3 + (1 if is_roof[v4] else 0)
                                if r4 > 2:
                                    continue
                                count_even[u4_0] = 1
                                count_even[u4_1] = 1
                                count_even[u4_2] = 1

                                for v5 in adj[v4]:
                                    if (
                                        v5 <= v1
                                        or v5 == v2
                                        or v5 == v3
                                        or v5 == v4
                                        or v0 not in adj_set[v5]
                                    ):
                                        continue
                                    u5_0, u5_1, u5_2 = CELL_UNITS[v5]
                                    if count_odd[u5_0] or count_odd[u5_1] or count_odd[u5_2]:
                                        continue
                                    r5 = r4 + (1 if is_roof[v5] else 0)
                                    if r5 == 0 or r5 > 2:
                                        continue

                                    count_odd[u5_0] = 1
                                    count_odd[u5_1] = 1
                                    count_odd[u5_2] = 1

                                    # Exact deadly-pattern invariant: count_even[u] == count_odd[u] <= 1 for all u in 0..26
                                    # (<= 1 is already maintained incrementally; verify exact equality on all touched units)
                                    valid = (
                                        count_even[u0_0] == count_odd[u0_0]
                                        and count_even[u0_1] == count_odd[u0_1]
                                        and count_even[u0_2] == count_odd[u0_2]
                                        and count_even[u1_0] == count_odd[u1_0]
                                        and count_even[u1_1] == count_odd[u1_1]
                                        and count_even[u1_2] == count_odd[u1_2]
                                        and count_even[u2_0] == count_odd[u2_0]
                                        and count_even[u2_1] == count_odd[u2_1]
                                        and count_even[u2_2] == count_odd[u2_2]
                                        and count_even[u3_0] == count_odd[u3_0]
                                        and count_even[u3_1] == count_odd[u3_1]
                                        and count_even[u3_2] == count_odd[u3_2]
                                        and count_even[u4_0] == count_odd[u4_0]
                                        and count_even[u4_1] == count_odd[u4_1]
                                        and count_even[u4_2] == count_odd[u4_2]
                                        and count_even[u5_0] == count_odd[u5_0]
                                        and count_even[u5_1] == count_odd[u5_1]
                                        and count_even[u5_2] == count_odd[u5_2]
                                    )

                                    count_odd[u5_0] = 0
                                    count_odd[u5_1] = 0
                                    count_odd[u5_2] = 0

                                    if not valid:
                                        continue

                                    path = (v0, v1, v2, v3, v4, v5)
                                    roofs = sorted(c for c in path if is_roof[c])

                                    # 1. UL-6 Type 1 (1 roof)
                                    if len(roofs) == 1:
                                        r = roofs[0]
                                        hit = cands[r] & pair_mask
                                        if hit:
                                            elims_1 = tuple(
                                                (r, d) for d in DIGITS_OF[hit]
                                            )
                                            return Step(
                                                tech=Tech.UNIQUE_RECTANGLE,
                                                tier=3,
                                                eliminations=elims_1,
                                                detail=(
                                                    f"Unique Loop (6) Type 1 {{{a},{b}}} "
                                                    f"({','.join(cell_name(c) for c in path)}) "
                                                    f"roof {cell_name(r)}"
                                                ),
                                            )
                                        continue

                                    # len(roofs) == 2 (r_a < r_b)
                                    r_a, r_b = roofs
                                    extra_a = cands[r_a] & (ALL ^ pair_mask)
                                    extra_b = cands[r_b] & (ALL ^ pair_mask)

                                    # 2. UL-6 Type 2 (2 roofs, peering or non-peering, same single extra digit x)
                                    if extra_a == extra_b and POPCOUNT[extra_a] == 1:
                                        x = LSB_DIGIT[extra_a]
                                        target_mask = PEER_MASK[r_a] & PEER_MASK[r_b]
                                        if target_mask:
                                            elims = tuple(
                                                (t, x)
                                                for t in _iter_cells_in_mask(target_mask)
                                                if values[t] == 0 and (cands[t] & extra_a)
                                            )
                                            if elims:
                                                return Step(
                                                    tech=Tech.UNIQUE_RECTANGLE,
                                                    tier=3,
                                                    eliminations=elims,
                                                    detail=(
                                                        f"Unique Loop (6) Type 2 {{{a},{b}}}+{{{x}}} "
                                                        f"({','.join(cell_name(c) for c in path)}) "
                                                        f"roofs {cell_name(r_a)},{cell_name(r_b)}"
                                                    ),
                                                )

                                    # Types 3 & 4 require peering roofs (opposite parity guaranteed by invariant)
                                    if r_b not in PEER_SET[r_a]:
                                        continue

                                    shared_units = [
                                        u for u in CELL_UNITS[r_a] if u in CELL_UNITS[r_b]
                                    ]

                                    # 3. UL-6 Type 3 (Naked Pair/Triple/Quad roof subset in shared units)
                                    union_extra = extra_a | extra_b
                                    n_extra = POPCOUNT[union_extra]
                                    if 1 <= n_extra <= 4:
                                        for u in shared_units:
                                            unit = UNITS[u]
                                            for m in (1, 2, 3):
                                                k = m + 1
                                                if n_extra > k:
                                                    continue
                                                eligible = [
                                                    p
                                                    for p in unit
                                                    if values[p] == 0
                                                    and p != r_a
                                                    and p != r_b
                                                    and (cands[p] & pair_mask) == 0
                                                    and POPCOUNT[union_extra | cands[p]] <= k
                                                ]
                                                if len(eligible) < m:
                                                    continue
                                                for partners in combinations(eligible, m):
                                                    subset_mask = union_extra
                                                    for p in partners:
                                                        subset_mask |= cands[p]
                                                    if POPCOUNT[subset_mask] != k:
                                                        continue
                                                    partner_set = set(partners)
                                                    elims_3: list[tuple[int, int]] = []
                                                    for t in unit:
                                                        if (
                                                            values[t] == 0
                                                            and t != r_a
                                                            and t != r_b
                                                            and t not in partner_set
                                                        ):
                                                            hit = cands[t] & subset_mask
                                                            if hit:
                                                                for d in DIGITS_OF[hit]:
                                                                    elims_3.append((t, d))
                                                    if elims_3:
                                                        p_str = ",".join(
                                                            cell_name(p) for p in partners
                                                        )
                                                        d_str = ",".join(
                                                            str(d) for d in DIGITS_OF[subset_mask]
                                                        )
                                                        return Step(
                                                            tech=Tech.UNIQUE_RECTANGLE,
                                                            tier=3,
                                                            eliminations=tuple(elims_3),
                                                            detail=(
                                                                f"Unique Loop (6) Type 3 {{{a},{b}}} "
                                                                f"subset={{{d_str}}} in {UNIT_NAMES[u]} "
                                                                f"({','.join(cell_name(c) for c in path)}) "
                                                                f"roofs {cell_name(r_a)},{cell_name(r_b)} "
                                                                f"partners=[{p_str}]"
                                                            ),
                                                        )

                                    # 4. UL-6 Type 4 (strong link on a or b in shared units)
                                    for u in shared_units:
                                        unit = UNITS[u]
                                        for strong_d, elim_d in ((a, b), (b, a)):
                                            s_bit = BIT[strong_d]
                                            if (
                                                (cands[r_a] & s_bit) == 0
                                                or (cands[r_b] & s_bit) == 0
                                            ):
                                                continue
                                            e_bit = BIT[elim_d]
                                            elims_4 = tuple(
                                                (r, elim_d)
                                                for r in (r_a, r_b)
                                                if cands[r] & e_bit
                                            )
                                            if not elims_4:
                                                continue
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
                                                    eliminations=elims_4,
                                                    detail=(
                                                        f"Unique Loop (6) Type 4 {{{a},{b}}} "
                                                        f"strong {strong_d} in {UNIT_NAMES[u]} "
                                                        f"({','.join(cell_name(c) for c in path)}) "
                                                        f"roofs {cell_name(r_a)},{cell_name(r_b)} "
                                                        f"-> elim {elim_d}"
                                                    ),
                                                )

                                count_even[u4_0] = 0
                                count_even[u4_1] = 0
                                count_even[u4_2] = 0
                            count_odd[u3_0] = 0
                            count_odd[u3_1] = 0
                            count_odd[u3_2] = 0
                        count_even[u2_0] = 0
                        count_even[u2_1] = 0
                        count_even[u2_2] = 0
                    count_odd[u1_0] = 0
                    count_odd[u1_1] = 0
                    count_odd[u1_2] = 0
                count_even[u0_0] = 0
                count_even[u0_1] = 0
                count_even[u0_2] = 0

    return None


def find_unique_rectangle(board: Board) -> Step | None:
    """Detect UR Types 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> Hidden UR -> 6-Cell Unique Loop."""
    placed = _unit_placed_masks(board.values)
    return (
        _find_ur_type1(board, placed)
        or _find_ur_type2(board, placed)
        or _find_ur_type3(board, placed)
        or _find_ur_type4(board, placed)
        or _find_ur_type5(board, placed)
        or _find_ur_type6(board, placed)
        or _find_hidden_ur(board, placed)
        or _find_unique_loop_6(board, placed)
    )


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
    find_finned_x_wing,
    find_finned_swordfish,
    find_jellyfish,
    find_bug_plus_one,
    find_unique_rectangle,
    find_wxyz_wing,
    find_naked_quad,
    find_hidden_quad,
)

_UNIQUENESS_DETECTORS: frozenset[Detector] = frozenset(
    (find_bug_plus_one, find_unique_rectangle)
)


def tier3_detectors(config: ScorerConfig) -> tuple[Detector, ...]:
    """Return canonical Tier 3 detector sequence for the given config."""
    if config.allow_uniqueness:
        return TIER3_DETECTORS
    return tuple(d for d in TIER3_DETECTORS if d not in _UNIQUENESS_DETECTORS)

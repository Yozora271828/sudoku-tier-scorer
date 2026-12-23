"""Tier 4 (Dynamic Chains & ALS-XZ) detectors and lazy auxiliary views.

Canonical Tier 4 SCAN_ORDER (Design.md v1.2 parity contract):
  1. X_CHAIN  (bit 22) — single-digit strong/weak alternating chains
  2. XY_CHAIN (bit 23) — bivalue-cell alternating chains (targets include non-bivalue cells)
  3. AIC      (bit 24) — general Alternating Inference Chains (cell + unit strong links)
  4. ALS_XZ   (bit 25) — disjoint Almost Locked Sets XZ-Rule (size 1..4, singly & doubly linked)

Chain tie-breaking: shortest odd link depth (1, 3, ..., <= max_aic_depth),
then smallest canonical start node s, then smallest end node t >= s.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations

from board import Board
from defs import ScorerConfig, Step, Tech
from tables import (
    ALL_CELLS_MASK,
    BIT,
    CELL_BIT,
    DIGITS_OF,
    N,
    PEER_MASK,
    PEERS,
    POPCOUNT,
    UNITS,
    cell_name,
)

NUM_NODES: int = N * 9  # 729 candidate nodes: cell * 9 + (digit - 1)


def _node_id(cell: int, digit: int) -> int:
    return cell * 9 + (digit - 1)


def _node_name(node: int) -> str:
    cell, d0 = divmod(node, 9)
    return f"{cell_name(cell)}({d0 + 1})"


def _iter_cells_in_mask(mask: int):
    """Yield cell indices 0..80 set in an 81-bit integer mask in ascending order."""
    while mask:
        lsb = mask & -mask
        yield lsb.bit_length() - 1
        mask ^= lsb


@dataclass(slots=True)
class LinkGraph:
    """Bipartite candidate implication graph over 729 (cell, digit) nodes."""

    cand_cells_mask: tuple[int, ...]
    is_bivalue_cell: tuple[bool, ...]
    strong_cell: tuple[tuple[int, ...], ...]
    strong_unit: tuple[tuple[int, ...], ...]
    strong_all: tuple[tuple[int, ...], ...]
    weak_peer: tuple[tuple[int, ...], ...]
    weak_bivalue_peer: tuple[tuple[int, ...], ...]
    weak_all: tuple[tuple[int, ...], ...]
    weak_all_set: tuple[frozenset[int], ...]


@dataclass(frozen=True, slots=True)
class ALS:
    """Almost Locked Set of size k in 1..4 within a single unit (k+1 candidates)."""

    cells: tuple[int, ...]
    cells_mask: int
    cand_mask: int
    any_peer_mask: int
    digit_cells: tuple[int, ...]  # indexed by digit 0..9
    digit_peers: tuple[int, ...]  # indexed by digit 0..9


def build_link_graph(board: Board) -> LinkGraph:
    """Construct strong and weak link adjacency lists for the current board."""
    values = board.values
    cands = board.cands

    cand_cells = [0] * 10
    is_biv = [False] * N
    strong_cell_sets: list[set[int]] = [set() for _ in range(NUM_NODES)]
    strong_unit_sets: list[set[int]] = [set() for _ in range(NUM_NODES)]
    weak_peer_sets: list[set[int]] = [set() for _ in range(NUM_NODES)]
    weak_biv_sets: list[set[int]] = [set() for _ in range(NUM_NODES)]
    weak_cell_sets: list[set[int]] = [set() for _ in range(NUM_NODES)]

    for c in range(N):
        if values[c] != 0:
            continue
        cm = cands[c]
        digits = DIGITS_OF[cm]
        biv = POPCOUNT[cm] == 2
        is_biv[c] = biv
        cb = CELL_BIT[c]
        for d in digits:
            cand_cells[d] |= cb

        # Cell-level strong (if bivalue) and weak links
        if len(digits) >= 2:
            for d1 in digits:
                u = c * 9 + (d1 - 1)
                for d2 in digits:
                    if d1 != d2:
                        v = c * 9 + (d2 - 1)
                        weak_cell_sets[u].add(v)
                        if biv:
                            strong_cell_sets[u].add(v)

    # Unit-level strong links (conjugate pairs: exactly 2 cells for digit d in a unit)
    for unit in UNITS:
        for d in range(1, 10):
            bit = BIT[d]
            c1 = -1
            c2 = -1
            cnt = 0
            for c in unit:
                if values[c] == 0 and (cands[c] & bit):
                    if cnt == 0:
                        c1 = c
                    elif cnt == 1:
                        c2 = c
                    cnt += 1
                    if cnt > 2:
                        break
            if cnt == 2:
                u = c1 * 9 + (d - 1)
                v = c2 * 9 + (d - 1)
                strong_unit_sets[u].add(v)
                strong_unit_sets[v].add(u)

    # Peer-level same-digit weak links
    for c in range(N):
        if values[c] != 0:
            continue
        cm = cands[c]
        for d in DIGITS_OF[cm]:
            bit = BIT[d]
            u = c * 9 + (d - 1)
            for p in PEERS[c]:
                if values[p] == 0 and (cands[p] & bit):
                    v = p * 9 + (d - 1)
                    weak_peer_sets[u].add(v)
                    if is_biv[c] and is_biv[p]:
                        weak_biv_sets[u].add(v)

    strong_cell = tuple(tuple(sorted(s)) for s in strong_cell_sets)
    strong_unit = tuple(tuple(sorted(s)) for s in strong_unit_sets)
    strong_all = tuple(
        tuple(sorted(strong_cell_sets[i] | strong_unit_sets[i]))
        for i in range(NUM_NODES)
    )
    weak_peer = tuple(tuple(sorted(s)) for s in weak_peer_sets)
    weak_biv = tuple(tuple(sorted(s)) for s in weak_biv_sets)
    weak_all_sets = tuple(
        frozenset(weak_cell_sets[i] | weak_peer_sets[i]) for i in range(NUM_NODES)
    )
    weak_all = tuple(tuple(sorted(s)) for s in weak_all_sets)

    return LinkGraph(
        cand_cells_mask=tuple(cand_cells),
        is_bivalue_cell=tuple(is_biv),
        strong_cell=strong_cell,
        strong_unit=strong_unit,
        strong_all=strong_all,
        weak_peer=weak_peer,
        weak_bivalue_peer=weak_biv,
        weak_all=weak_all,
        weak_all_set=weak_all_sets,
    )


def build_als_list(board: Board) -> tuple[ALS, ...]:
    """Enumerate all ALSs of size 1..4 per unit, deduped & sorted by (len(cells), cells)."""
    values = board.values
    cands = board.cands
    seen: dict[tuple[int, ...], int] = {}

    for unit in UNITS:
        empty_u = [c for c in unit if values[c] == 0]
        n_empty = len(empty_u)
        if n_empty < 2:
            continue
        max_k = min(4, n_empty - 1)
        for k in range(1, max_k + 1):
            # Zero-side-effect speedup: any cell with > k+1 candidates cannot be in a size-k ALS
            eligible = [c for c in empty_u if POPCOUNT[cands[c]] <= k + 1]
            if len(eligible) < k:
                continue
            target_cands = k + 1
            for combo in combinations(eligible, k):
                union_mask = 0
                for c in combo:
                    union_mask |= cands[c]
                if POPCOUNT[union_mask] == target_cands:
                    if combo not in seen:
                        seen[combo] = union_mask

    als_items: list[ALS] = []
    for cells in sorted(seen.keys(), key=lambda t: (len(t), t)):
        cand_mask = seen[cells]
        cells_mask = 0
        any_peer = 0
        digit_cells = [0] * 10
        digit_peers = [0] * 10
        for c in cells:
            cb = CELL_BIT[c]
            cells_mask |= cb
            any_peer |= PEER_MASK[c]
        for d in DIGITS_OF[cand_mask]:
            bit = BIT[d]
            dc = 0
            dp = ALL_CELLS_MASK
            for c in cells:
                if cands[c] & bit:
                    dc |= CELL_BIT[c]
                    dp &= PEER_MASK[c]
            digit_cells[d] = dc
            digit_peers[d] = dp
        als_items.append(
            ALS(
                cells=cells,
                cells_mask=cells_mask,
                cand_mask=cand_mask,
                any_peer_mask=any_peer,
                digit_cells=tuple(digit_cells),
                digit_peers=tuple(digit_peers),
            )
        )

    return tuple(als_items)


class Tier4Aux:
    """Lazy auxiliary container built only after Tiers 1–3 stall."""

    __slots__ = ("board", "max_aic_depth", "_graph", "_als")

    def __init__(self, board: Board, max_aic_depth: int = 12) -> None:
        self.board = board
        self.max_aic_depth = max_aic_depth
        self._graph: LinkGraph | None = None
        self._als: tuple[ALS, ...] | None = None

    def graph(self) -> LinkGraph:
        if self._graph is None:
            self._graph = build_link_graph(self.board)
        return self._graph

    def als_list(self) -> tuple[ALS, ...]:
        if self._als is None:
            self._als = build_als_list(self.board)
        return self._als

    @property
    def has_als(self) -> bool:
        return self._als is not None


def build_aux_views(board: Board, cfg: ScorerConfig | None = None) -> Tier4Aux:
    """Create lazy Tier 4 auxiliary view wrapper for the current board."""
    depth = cfg.max_aic_depth if cfg is not None else 12
    return Tier4Aux(board, max_aic_depth=depth)


def _format_chain(
    s: int,
    t: int,
    parent_on: list[int],
    parent_off: list[int],
    depth: int,
) -> str:
    """Reconstruct alternating strong (=) / weak (-) chain string from s(OFF) to t(ON)."""
    nodes = [t]
    cur = t
    is_on = True
    for _ in range(depth):
        if is_on:
            cur = parent_on[cur]
        else:
            cur = parent_off[cur]
        nodes.append(cur)
        is_on = not is_on
    nodes.reverse()
    parts = [_node_name(nodes[0])]
    for i in range(1, len(nodes)):
        sep = " = " if (i % 2 == 1) else " - "
        parts.append(sep + _node_name(nodes[i]))
    return "".join(parts)


def _chain_eliminations(
    graph: LinkGraph,
    mode: str,
    s: int,
    t: int,
) -> tuple[tuple[int, int], ...]:
    """Compute canonical sorted eliminations for valid endpoint pair (s, t) with t > s."""
    c_s, d0_s = divmod(s, 9)
    c_t, d0_t = divmod(t, 9)
    d_s = d0_s + 1
    d_t = d0_t + 1

    if mode in ("x_chain", "xy_chain"):
        if d_s != d_t:
            return ()
        # Decoupled from traversal: eliminate from ALL board cells (including non-bivalue)
        target_mask = (
            PEER_MASK[c_s]
            & PEER_MASK[c_t]
            & graph.cand_cells_mask[d_s]
            & ~(CELL_BIT[c_s] | CELL_BIT[c_t])
        )
        if not target_mask:
            return ()
        return tuple((c, d_s) for c in _iter_cells_in_mask(target_mask))

    # AIC: full weak_all[s] ∩ weak_all[t] excluding s and t
    common_weak = graph.weak_all_set[s] & graph.weak_all_set[t]
    if not common_weak:
        return ()
    elims: list[tuple[int, int]] = []
    for w in common_weak:
        if w != s and w != t:
            cw, dw0 = divmod(w, 9)
            elims.append((cw, dw0 + 1))
    if not elims:
        return ()
    elims.sort()
    return tuple(elims)


def _find_chain(
    graph: LinkGraph,
    mode: str,
    max_depth: int,
) -> Step | None:
    """Unified shortest-chain-first branch-and-bound BFS over strong/weak links."""
    if max_depth < 1:
        return None

    if mode == "x_chain":
        tech = Tech.X_CHAIN
        strong_adj = graph.strong_unit
        weak_adj = graph.weak_peer
        start_nodes = [
            c * 9 + (d - 1) for d in range(1, 10) for c in range(N)
        ]
    elif mode == "xy_chain":
        tech = Tech.XY_CHAIN
        strong_adj = graph.strong_cell
        weak_adj = graph.weak_bivalue_peer
        start_nodes = [
            c * 9 + d0
            for c in range(N)
            if graph.is_bivalue_cell[c]
            for d0 in range(9)
        ]
    elif mode == "aic":
        tech = Tech.AIC
        strong_adj = graph.strong_all
        weak_adj = graph.weak_all
        start_nodes = list(range(NUM_NODES))
    else:
        raise ValueError(f"Unknown chain mode: {mode}")

    best_depth = max_depth + 1
    best_step: Step | None = None

    for s in start_nodes:
        # Zero-side-effect speedup: no outgoing strong link means no chain can start here
        if not strong_adj[s]:
            continue
        limit = max_depth if best_depth > max_depth else best_depth - 2
        if limit < 1:
            break

        visited_off = [False] * NUM_NODES
        visited_on = [False] * NUM_NODES
        parent_off = [-1] * NUM_NODES
        parent_on = [-1] * NUM_NODES

        visited_off[s] = True
        frontier = [s]
        depth = 0
        found_for_s = False

        while frontier and depth < limit:
            # Odd depth: strong links OFF -> ON
            depth += 1
            next_on: list[int] = []
            for u in frontier:
                for v in strong_adj[u]:
                    if not visited_on[v]:
                        visited_on[v] = True
                        parent_on[v] = u
                        next_on.append(v)

            if not next_on:
                break

            next_on.sort()
            # Check endpoints in canonical ascending order (t == s or t > s)
            for t in next_on:
                if t == s:
                    cs, d0 = divmod(s, 9)
                    ds = d0 + 1
                    chain_str = _format_chain(s, t, parent_on, parent_off, depth)
                    best_depth = depth
                    best_step = Step(
                        tech=tech,
                        tier=4,
                        placements=((cs, ds),),
                        detail=f"self-confirm {cell_name(cs)}={ds} [len={depth}]: {chain_str}",
                    )
                    found_for_s = True
                    break
                if t > s:
                    elims = _chain_eliminations(graph, mode, s, t)
                    if elims:
                        chain_str = _format_chain(s, t, parent_on, parent_off, depth)
                        elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
                        best_depth = depth
                        best_step = Step(
                            tech=tech,
                            tier=4,
                            eliminations=elims,
                            detail=f"[len={depth}] {chain_str} => {elim_str}",
                        )
                        found_for_s = True
                        break

            if found_for_s or depth >= limit:
                break

            # Even depth: weak links ON -> OFF
            depth += 1
            next_off: list[int] = []
            for v in next_on:
                for u in weak_adj[v]:
                    if not visited_off[u]:
                        visited_off[u] = True
                        parent_off[u] = v
                        next_off.append(u)
            frontier = next_off

    return best_step


def find_x_chain(board: Board, aux: Tier4Aux) -> Step | None:
    """Find shortest canonical X-Chain (single-digit strong/weak links, bit 22)."""
    return _find_chain(aux.graph(), "x_chain", aux.max_aic_depth)


def find_xy_chain(board: Board, aux: Tier4Aux) -> Step | None:
    """Find shortest canonical XY-Chain (bivalue body, all-cell targets, bit 23)."""
    return _find_chain(aux.graph(), "xy_chain", aux.max_aic_depth)


def find_aic(board: Board, aux: Tier4Aux) -> Step | None:
    """Find shortest canonical AIC (all strong/weak links, bit 24)."""
    return _find_chain(aux.graph(), "aic", aux.max_aic_depth)


def find_als_xz(board: Board, aux: Tier4Aux) -> Step | None:
    """Find first canonical disjoint ALS-XZ (singly & doubly linked, bit 25).

    Canonical pair scan order: for i in range(N): for j in range(i + 1, N)
    over the (len(cells), cells)-sorted ALS list.
    """
    als_list = aux.als_list()
    n_als = len(als_list)
    if n_als < 2:
        return None

    cand_cells_mask = aux.graph().cand_cells_mask

    for i in range(n_als):
        a = als_list[i]
        a_cells = a.cells_mask
        a_cands = a.cand_mask
        a_dcells = a.digit_cells
        a_dpeers = a.digit_peers

        for j in range(i + 1, n_als):
            b = als_list[j]
            b_cells = b.cells_mask
            if a_cells & b_cells:
                continue
            if not (a_cells & b.any_peer_mask):
                continue

            common = a_cands & b.cand_mask
            if POPCOUNT[common] < 2:
                continue

            b_dpeers = b.digit_peers
            rccs: list[int] = []
            for d in DIGITS_OF[common]:
                if (a_dcells[d] & b_dpeers[d]) == a_dcells[d]:
                    rccs.append(d)
                    if len(rccs) > 2:
                        break

            n_rcc = len(rccs)
            if n_rcc == 1:
                x = rccs[0]
                union_cells = a_cells | b_cells
                elim_set: set[tuple[int, int]] = set()
                for z in DIGITS_OF[common ^ BIT[x]]:
                    target = (
                        a_dpeers[z] & b_dpeers[z] & ~union_cells & cand_cells_mask[z]
                    )
                    if target:
                        for c in _iter_cells_in_mask(target):
                            elim_set.add((c, z))
                if elim_set:
                    elims = tuple(sorted(elim_set))
                    a_str = ",".join(cell_name(c) for c in a.cells)
                    b_str = ",".join(cell_name(c) for c in b.cells)
                    elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
                    return Step(
                        tech=Tech.ALS_XZ,
                        tier=4,
                        eliminations=elims,
                        detail=f"Singly-linked RCC={x} A=[{a_str}] B=[{b_str}] => {elim_str}",
                    )

            elif n_rcc == 2:
                x1, x2 = rccs[0], rccs[1]
                rcc_mask = BIT[x1] | BIT[x2]
                union_cells = a_cells | b_cells
                elim_set = set()

                # Eliminate both RCCs from common peers outside A ∪ B
                for x in (x1, x2):
                    target = (
                        a_dpeers[x] & b_dpeers[x] & ~union_cells & cand_cells_mask[x]
                    )
                    if target:
                        for c in _iter_cells_in_mask(target):
                            elim_set.add((c, x))

                # Non-RCC digits in A eliminate from peers outside A (including inside B)
                for d in DIGITS_OF[a_cands & ~rcc_mask]:
                    target = a_dpeers[d] & ~a_cells & cand_cells_mask[d]
                    if target:
                        for c in _iter_cells_in_mask(target):
                            elim_set.add((c, d))

                # Non-RCC digits in B eliminate from peers outside B (including inside A)
                for d in DIGITS_OF[b.cand_mask & ~rcc_mask]:
                    target = b_dpeers[d] & ~b_cells & cand_cells_mask[d]
                    if target:
                        for c in _iter_cells_in_mask(target):
                            elim_set.add((c, d))

                if elim_set:
                    elims = tuple(sorted(elim_set))
                    a_str = ",".join(cell_name(c) for c in a.cells)
                    b_str = ",".join(cell_name(c) for c in b.cells)
                    elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
                    return Step(
                        tech=Tech.ALS_XZ,
                        tier=4,
                        eliminations=elims,
                        detail=(
                            f"Doubly-linked RCC={{{x1},{x2}}} "
                            f"A=[{a_str}] B=[{b_str}] => {elim_str}"
                        ),
                    )

    return None


Tier4Detector = Callable[[Board, Tier4Aux], Step | None]

TIER4_DETECTORS: tuple[Tier4Detector, ...] = (
    find_x_chain,
    find_xy_chain,
    find_aic,
    find_als_xz,
)


def tier4_detectors(cfg: ScorerConfig | None = None) -> tuple[Tier4Detector, ...]:
    """Return Tier 4 detectors in canonical SCAN_ORDER."""
    return TIER4_DETECTORS

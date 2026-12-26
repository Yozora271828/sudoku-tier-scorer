"""Tier 4 (Dynamic Chains, ALS & Sue de Coq) detectors and lazy auxiliary views.

Canonical Tier 4 SCAN_ORDER (Design.md parity contract):
  1. X_CHAIN         (bit 22) — single-digit strong/weak alternating chains
  2. GROUPED_X_CHAIN (bit 22) — single-digit alternating chains with box-line mini-group nodes
  3. XY_CHAIN        (bit 23) — bivalue-cell alternating chains (targets include non-bivalue cells)
  4. AIC             (bit 24) — general Alternating Inference Chains (cell + unit strong links)
  5. ALS_XZ          (bit 25) — disjoint Almost Locked Sets XZ-Rule (size 1..4, singly & doubly linked)
  6. SUE_DE_COQ      (bit 27) — classic & extended two-sector disjoint subsets
  7. ALS_XY_WING     (bit 26) — 3-ALS wing over pairwise-disjoint ALSs (size 1..4)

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
    BOX_COLS,
    BOX_LINE_INTERSECTIONS,
    BOX_ROWS,
    BOXES,
    CELL_BIT,
    DIGITS_OF,
    N,
    PEER_MASK,
    PEERS,
    POPCOUNT,
    UNIT_NAMES,
    UNITS,
    cell_name,
)

NUM_NODES: int = N * 9  # 729 candidate nodes: cell * 9 + (digit - 1)

_UNIT_CELL_MASKS: tuple[int, ...] = tuple(
    sum(CELL_BIT[c] for c in unit) for unit in UNITS
)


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
    weak_peer_set: tuple[frozenset[int], ...]
    weak_bivalue_peer: tuple[tuple[int, ...], ...]
    weak_bivalue_peer_set: tuple[frozenset[int], ...]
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
    weak_peer_fsets = tuple(frozenset(s) for s in weak_peer_sets)
    weak_peer = tuple(tuple(sorted(s)) for s in weak_peer_sets)
    weak_biv_fsets = tuple(frozenset(s) for s in weak_biv_sets)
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
        weak_peer_set=weak_peer_fsets,
        weak_bivalue_peer=weak_biv,
        weak_bivalue_peer_set=weak_biv_fsets,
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


def build_rcc_adj(als_list: tuple[ALS, ...]) -> tuple[tuple[tuple[int, int], ...], ...]:
    """Build per-ALS RCC adjacency list of (neighbor_idx, rcc_mask) in ascending neighbor order."""
    n = len(als_list)
    adj: list[list[tuple[int, int]]] = [[] for _ in range(n)]

    for i in range(n):
        a = als_list[i]
        a_cells = a.cells_mask
        a_peers = a.any_peer_mask
        a_cands = a.cand_mask
        a_dcells = a.digit_cells

        for j in range(i + 1, n):
            b = als_list[j]
            b_cells = b.cells_mask
            if a_cells & b_cells:
                continue
            # Lossless pruning #1: skip immediately if no cell in B sees any cell in A
            if (a_peers & b_cells) == 0:
                continue
            common = a_cands & b.cand_mask
            if common == 0:
                continue
            b_dpeers = b.digit_peers
            rcc_mask = 0
            for d in DIGITS_OF[common]:
                if (a_dcells[d] & b_dpeers[d]) == a_dcells[d]:
                    rcc_mask |= BIT[d]
            if rcc_mask:
                adj[i].append((j, rcc_mask))
                adj[j].append((i, rcc_mask))

    return tuple(tuple(nbrs) for nbrs in adj)


class Tier4Aux:
    """Lazy auxiliary container built only after Tiers 1–3 stall."""

    __slots__ = ("board", "max_aic_depth", "_graph", "_als", "_rcc_adj")

    def __init__(self, board: Board, max_aic_depth: int = 12) -> None:
        self.board = board
        self.max_aic_depth = max_aic_depth
        self._graph: LinkGraph | None = None
        self._als: tuple[ALS, ...] | None = None
        self._rcc_adj: tuple[tuple[tuple[int, int], ...], ...] | None = None

    def graph(self) -> LinkGraph:
        if self._graph is None:
            self._graph = build_link_graph(self.board)
        return self._graph

    def als_list(self) -> tuple[ALS, ...]:
        if self._als is None:
            self._als = build_als_list(self.board)
        return self._als

    def rcc_adj(self) -> tuple[tuple[tuple[int, int], ...], ...]:
        if self._rcc_adj is None:
            self._rcc_adj = build_rcc_adj(self.als_list())
        return self._rcc_adj

    @property
    def has_als(self) -> bool:
        return self._als is not None


def build_aux_views(board: Board, cfg: ScorerConfig | None = None) -> Tier4Aux:
    """Create lazy Tier 4 auxiliary view wrapper for the current board."""
    depth = cfg.max_aic_depth if cfg is not None else 12
    return Tier4Aux(board, max_aic_depth=depth)


def _reconstruct_path(
    s: int,
    t: int,
    parent_on: list[int],
    parent_off: list[int],
    depth: int,
) -> list[int]:
    """Reconstruct deterministic BFS alternating node path [s, ..., t] of length depth + 1."""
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
    return nodes


def _format_chain_path(path: list[int], closed: bool = False) -> str:
    """Format alternating strong (=) / weak (-) chain or continuous loop string."""
    parts = [_node_name(path[0])]
    for i in range(1, len(path)):
        sep = " = " if (i % 2 == 1) else " - "
        parts.append(sep + _node_name(path[i]))
    if closed:
        parts.append(" - " + _node_name(path[0]))
    return "".join(parts)


def _continuous_loop_eliminations(
    graph: LinkGraph,
    mode: str,
    path: list[int],
) -> tuple[tuple[int, int], ...]:
    """Compute union of eliminations across all weak links in a simple alternating ring."""
    n_path = len(path)
    elim_set: set[tuple[int, int]] = set()

    if mode in ("x_chain", "xy_chain"):
        cand_cells_mask = graph.cand_cells_mask
        for idx in range(1, n_path, 2):
            a = path[idx]
            b = path[(idx + 1) % n_path]
            c_a, d0_a = divmod(a, 9)
            c_b, d0_b = divmod(b, 9)
            if d0_a != d0_b:
                continue
            d = d0_a + 1
            target_mask = (
                PEER_MASK[c_a]
                & PEER_MASK[c_b]
                & cand_cells_mask[d]
                & ~(CELL_BIT[c_a] | CELL_BIT[c_b])
            )
            if target_mask:
                for c in _iter_cells_in_mask(target_mask):
                    elim_set.add((c, d))
    else:
        weak_all_set = graph.weak_all_set
        for idx in range(1, n_path, 2):
            a = path[idx]
            b = path[(idx + 1) % n_path]
            common_weak = weak_all_set[a] & weak_all_set[b]
            for w in common_weak:
                if w != a and w != b:
                    cw, dw0 = divmod(w, 9)
                    elim_set.add((cw, dw0 + 1))

    if not elim_set:
        return ()
    return tuple(sorted(elim_set))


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


_CNL_DFS_BUDGET: int = 512


def _find_simple_ring_path(
    s: int,
    t: int,
    depth: int,
    dist_off: list[int],
    dist_on: list[int],
    strong_adj: tuple[tuple[int, ...], ...],
    weak_adj: tuple[tuple[int, ...], ...],
    eval_ring: Callable[[list[int]], tuple[tuple[int, int], ...]],
) -> tuple[list[int], tuple[tuple[int, int], ...]] | None:
    """Find a simple alternating path [s, ..., t] of exact odd length `depth`
    in the BFS layer DAG whose closed loop yields non-empty eliminations."""
    path = [0] * (depth + 1)
    path[depth] = t
    used = {t}
    budget = _CNL_DFS_BUDGET

    def dfs(k: int, cur: int) -> tuple[list[int], tuple[tuple[int, int], ...]] | None:
        nonlocal budget
        if k == 1:
            if s in strong_adj[cur]:
                path[0] = s
                cand_path = path.copy()
                elims = eval_ring(cand_path)
                if elims:
                    return cand_path, elims
            return None

        if budget <= 0:
            return None
        budget -= 1

        target_layer = k - 1
        if k & 1:
            for u in strong_adj[cur]:
                if dist_off[u] == target_layer and u not in used:
                    used.add(u)
                    path[target_layer] = u
                    res = dfs(target_layer, u)
                    if res is not None:
                        return res
                    used.remove(u)
        else:
            for v in weak_adj[cur]:
                if dist_on[v] == target_layer and v not in used:
                    used.add(v)
                    path[target_layer] = v
                    res = dfs(target_layer, v)
                    if res is not None:
                        return res
                    used.remove(v)
        return None

    return dfs(depth, t)


def _find_chain(
    graph: LinkGraph,
    mode: str,
    max_depth: int,
) -> Step | None:
    """Unified shortest-chain-first branch-and-bound BFS with ring-aware CNL upgrade.

    C++20 parity contract for parent recording: every BFS level's frontier (both OFF
    and ON) is expanded in strictly ascending node-index order, adjacency lists are
    strictly ascending, and parent_on/parent_off is written only on first visit to each
    (node, polarity) state and never overwritten.
    """
    if max_depth < 1:
        return None

    if mode == "x_chain":
        tech = Tech.X_CHAIN
        strong_adj = graph.strong_unit
        weak_adj = graph.weak_peer
        weak_set = graph.weak_peer_set
        start_nodes = [
            c * 9 + (d - 1) for d in range(1, 10) for c in range(N)
        ]
    elif mode == "xy_chain":
        tech = Tech.XY_CHAIN
        strong_adj = graph.strong_cell
        weak_adj = graph.weak_bivalue_peer
        weak_set = graph.weak_bivalue_peer_set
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
        weak_set = graph.weak_all_set
        start_nodes = list(range(NUM_NODES))
    else:
        raise ValueError(f"Unknown chain mode: {mode}")

    eval_ring = lambda p: _continuous_loop_eliminations(graph, mode, p)
    best_depth = max_depth + 1
    best_step: Step | None = None

    for s in start_nodes:
        # Zero-side-effect speedup: no outgoing strong link means no chain can start here
        if not strong_adj[s]:
            continue
        limit = max_depth if best_depth > max_depth else best_depth - 2
        if limit < 1:
            break

        dist_off = [-1] * NUM_NODES
        dist_on = [-1] * NUM_NODES
        parent_off = [-1] * NUM_NODES
        parent_on = [-1] * NUM_NODES

        dist_off[s] = 0
        frontier = [s]
        depth = 0
        found_for_s = False

        while frontier and depth < limit:
            # Odd depth: strong links OFF -> ON (frontier is strictly ascending)
            depth += 1
            next_on: list[int] = []
            cnl_revisit: list[int] = []
            cnl_revisit_seen: set[int] = set()
            weak_s = weak_set[s]
            for u in frontier:
                for v in strong_adj[u]:
                    if dist_on[v] == -1:
                        dist_on[v] = depth
                        parent_on[v] = u
                        next_on.append(v)
                    elif (
                        depth >= 3
                        and v > s
                        and v in weak_s
                        and v not in cnl_revisit_seen
                    ):
                        cnl_revisit_seen.add(v)
                        cnl_revisit.append(v)

            if not next_on and not cnl_revisit:
                break

            next_on.sort()
            endpoints = sorted(next_on + cnl_revisit) if cnl_revisit else next_on
            # Check endpoints in canonical ascending order (t == s or t > s)
            for t in endpoints:
                if t == s:
                    cs, d0 = divmod(s, 9)
                    ds = d0 + 1
                    path = _reconstruct_path(s, t, parent_on, parent_off, depth)
                    chain_str = _format_chain_path(path, closed=False)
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
                    is_revisit = dist_on[t] != depth
                    # Ring-aware Continuous Nice Loop upgrade (with simple-ring DAG fallback)
                    if depth >= 3 and t in weak_s:
                        ring_res: tuple[list[int], tuple[tuple[int, int], ...]] | None = None
                        fast_simple_zero = False
                        if not is_revisit:
                            path = _reconstruct_path(s, t, parent_on, parent_off, depth)
                            if len(set(path)) == len(path):
                                ring_elims = eval_ring(path)
                                if ring_elims:
                                    ring_res = (path, ring_elims)
                                else:
                                    fast_simple_zero = True
                        if ring_res is None:
                            ring_res = _find_simple_ring_path(
                                s,
                                t,
                                depth,
                                dist_off,
                                dist_on,
                                strong_adj,
                                weak_adj,
                                eval_ring,
                            )
                        if ring_res is not None:
                            ring_path, ring_elims = ring_res
                            chain_str = _format_chain_path(ring_path, closed=True)
                            elim_str = ", ".join(
                                f"{cell_name(c)}!={d}" for c, d in ring_elims
                            )
                            best_depth = depth
                            best_step = Step(
                                tech=tech,
                                tier=4,
                                eliminations=ring_elims,
                                detail=(
                                    f"Continuous Loop [len={depth + 1}] "
                                    f"{chain_str} => {elim_str}"
                                ),
                            )
                            found_for_s = True
                            break
                        if is_revisit or fast_simple_zero:
                            continue

                    elims = _chain_eliminations(graph, mode, s, t)
                    if elims:
                        path = _reconstruct_path(s, t, parent_on, parent_off, depth)
                        chain_str = _format_chain_path(path, closed=False)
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

            if found_for_s or not next_on or depth + 1 >= limit:
                break

            # Even depth: weak links ON -> OFF (next_on is strictly ascending)
            depth += 1
            next_off: list[int] = []
            for v in next_on:
                for u in weak_adj[v]:
                    if dist_off[u] == -1:
                        dist_off[u] = depth
                        parent_off[u] = v
                        next_off.append(u)
            next_off.sort()
            frontier = next_off

    return best_step


def find_x_chain(board: Board, aux: Tier4Aux) -> Step | None:
    """Find shortest canonical X-Chain (single-digit strong/weak links, bit 22)."""
    return _find_chain(aux.graph(), "x_chain", aux.max_aic_depth)


def _format_group_node(cells: tuple[int, ...]) -> str:
    if len(cells) == 1:
        return cell_name(cells[0])
    return "[" + "/".join(cell_name(c) for c in cells) + "]"


def _format_grouped_chain_path(
    nodes: list[tuple[int, ...]],
    path: list[int],
    closed: bool = False,
) -> str:
    """Format alternating strong (=) / weak (-) grouped chain or continuous loop string."""
    parts = [_format_group_node(nodes[path[0]])]
    for i in range(1, len(path)):
        sep = " = " if (i % 2 == 1) else " - "
        parts.append(sep + _format_group_node(nodes[path[i]]))
    if closed:
        parts.append(" - " + _format_group_node(nodes[path[0]]))
    return "".join(parts)


def _format_grouped_chain(
    nodes: list[tuple[int, ...]],
    s: int,
    t: int,
    parent_on: list[int],
    parent_off: list[int],
    depth: int,
) -> str:
    """Reconstruct alternating strong (=) / weak (-) grouped chain string."""
    path = _reconstruct_path(s, t, parent_on, parent_off, depth)
    return _format_grouped_chain_path(nodes, path, closed=False)


def _grouped_continuous_loop_eliminations(
    d: int,
    cand_mask_d: int,
    node_mask: list[int],
    node_peers: list[int],
    path: list[int],
) -> tuple[tuple[int, int], ...]:
    """Compute union of eliminations across all weak links in a grouped X-Chain ring."""
    n_path = len(path)
    target = 0
    for idx in range(1, n_path, 2):
        a = path[idx]
        b = path[(idx + 1) % n_path]
        target |= (
            node_peers[a]
            & node_peers[b]
            & ~(node_mask[a] | node_mask[b])
            & cand_mask_d
        )
    if not target:
        return ()
    return tuple((c, d) for c in _iter_cells_in_mask(target))


def _build_grouped_digit_graph(
    board: Board,
    d: int,
    cand_mask_d: int,
) -> tuple[
    list[tuple[int, ...]],
    list[int],
    list[int],
    tuple[tuple[int, ...], ...],
    tuple[tuple[int, ...], ...],
]:
    """Build canonical single-cell + box-line group implication graph for digit d.

    Node ordering (M <= 135):
      1. Single-cell nodes (c,) in ascending cell index 0..80.
      2. Box-line group nodes (2- or 3-cell intersections) in canonical
         (b in 0..8, u in BOX_ROWS[b] + BOX_COLS[b]) order.
    """
    values = board.values
    cands = board.cands
    bit = BIT[d]

    nodes: list[tuple[int, ...]] = []
    node_mask: list[int] = []
    node_peers: list[int] = []

    for c in _iter_cells_in_mask(cand_mask_d):
        nodes.append((c,))
        node_mask.append(CELL_BIT[c])
        node_peers.append(PEER_MASK[c])

    for b in range(9):
        for u in BOX_ROWS[b] + BOX_COLS[b]:
            inter = BOX_LINE_INTERSECTIONS[(b, u)]
            g_cells = tuple(
                c for c in inter if values[c] == 0 and (cands[c] & bit)
            )
            if len(g_cells) >= 2:
                gm = 0
                gp = ALL_CELLS_MASK
                for c in g_cells:
                    gm |= CELL_BIT[c]
                    gp &= PEER_MASK[c]
                nodes.append(g_cells)
                node_mask.append(gm)
                node_peers.append(gp)

    # Add 2-cell non-corner arm subsets for 5-cell cross Empty Rectangles
    # so box strong links ([r1c1/r2c1/r3c1] = [r1c2/r1c3] and transpose) are never missed.
    for b in range(9):
        box_pos = [c for c in BOXES[b] if values[c] == 0 and (cands[c] & bit)]
        if len(box_pos) != 5:
            continue
        for er_row_u in BOX_ROWS[b]:
            er_row = er_row_u
            found_er = False
            for er_col_u in BOX_COLS[b]:
                er_col = er_col_u - 9
                corner = er_row * 9 + er_col
                if values[corner] != 0 or (cands[corner] & bit) == 0:
                    continue
                row_arm: list[int] = []
                col_arm: list[int] = []
                valid_er = True
                for c in box_pos:
                    if c == corner:
                        continue
                    if (c // 9) == er_row:
                        row_arm.append(c)
                    elif (c % 9) == er_col:
                        col_arm.append(c)
                    else:
                        valid_er = False
                        break
                if valid_er and len(row_arm) == 2 and len(col_arm) == 2:
                    for g_cells in ((row_arm[0], row_arm[1]), (col_arm[0], col_arm[1])):
                        nodes.append(g_cells)
                        node_mask.append(CELL_BIT[g_cells[0]] | CELL_BIT[g_cells[1]])
                        node_peers.append(PEER_MASK[g_cells[0]] & PEER_MASK[g_cells[1]])
                    found_er = True
                    break
            if found_er:
                break

    m = len(nodes)
    strong_sets: list[set[int]] = [set() for _ in range(m)]
    for u in range(27):
        u_mask = _UNIT_CELL_MASKS[u] & cand_mask_d
        if u_mask.bit_count() < 2:
            continue
        in_u = [i for i in range(m) if (node_mask[i] & u_mask) == node_mask[i]]
        n_in_u = len(in_u)
        for a_idx in range(n_in_u):
            i = in_u[a_idx]
            mi = node_mask[i]
            for b_idx in range(a_idx + 1, n_in_u):
                j = in_u[b_idx]
                mj = node_mask[j]
                if (mi & mj) == 0 and (mi | mj) == u_mask:
                    strong_sets[i].add(j)
                    strong_sets[j].add(i)

    # Explicitly deduplicate and sort strong_adj in ascending node-index order
    strong_adj = tuple(tuple(sorted(s)) for s in strong_sets)

    weak_lists: list[list[int]] = [[] for _ in range(m)]
    for i in range(m):
        mi = node_mask[i]
        pi = node_peers[i]
        for j in range(i + 1, m):
            mj = node_mask[j]
            if (mi & mj) == 0 and (mj & pi) == mj:
                weak_lists[i].append(j)
                weak_lists[j].append(i)
    weak_adj = tuple(tuple(lst) for lst in weak_lists)

    return nodes, node_mask, node_peers, strong_adj, weak_adj


def _grouped_x_chain_endpoint_step(
    d: int,
    cand_mask_d: int,
    nodes: list[tuple[int, ...]],
    node_mask: list[int],
    node_peers: list[int],
    s: int,
    t: int,
    depth: int,
    format_chain: Callable[[], str],
) -> Step | None:
    """Build a Grouped X-Chain Step for endpoint pair (s, t) with t >= s, or None."""
    if t == s:
        if len(nodes[s]) == 1:
            cs = nodes[s][0]
            chain_str = format_chain()
            return Step(
                tech=Tech.X_CHAIN,
                tier=4,
                placements=((cs, d),),
                detail=(
                    f"Grouped X-Chain d={d} self-confirm {cell_name(cs)}={d} "
                    f"[len={depth}]: {chain_str}"
                ),
            )
        target = node_peers[s] & ~node_mask[s] & cand_mask_d
        if not target:
            return None
        elims = tuple((c, d) for c in _iter_cells_in_mask(target))
        chain_str = format_chain()
        elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
        return Step(
            tech=Tech.X_CHAIN,
            tier=4,
            eliminations=elims,
            detail=(
                f"Grouped X-Chain d={d} self-confirm {_format_group_node(nodes[s])} "
                f"[len={depth}]: {chain_str} => {elim_str}"
            ),
        )

    if t > s:
        target = (
            node_peers[s]
            & node_peers[t]
            & ~(node_mask[s] | node_mask[t])
            & cand_mask_d
        )
        if not target:
            return None
        elims = tuple((c, d) for c in _iter_cells_in_mask(target))
        chain_str = format_chain()
        elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
        return Step(
            tech=Tech.X_CHAIN,
            tier=4,
            eliminations=elims,
            detail=f"Grouped X-Chain d={d} [len={depth}] {chain_str} => {elim_str}",
        )

    return None


def find_grouped_x_chain(board: Board, aux: Tier4Aux) -> Step | None:
    """Find shortest canonical Grouped X-Chain (single-digit with box-line groups, bit 22)."""
    max_depth = aux.max_aic_depth
    if max_depth < 1:
        return None

    cand_cells_mask = aux.graph().cand_cells_mask
    best_depth = max_depth + 1
    best_step: Step | None = None

    for d in range(1, 10):
        # Zero-side-effect speedup: no strictly shorter odd chain than depth 1 is possible
        if best_depth == 1:
            break
        cand_mask_d = cand_cells_mask[d]
        if cand_mask_d.bit_count() < 2:
            continue

        nodes, node_mask, node_peers, strong_adj, weak_adj = (
            _build_grouped_digit_graph(board, d, cand_mask_d)
        )
        weak_set = tuple(frozenset(lst) for lst in weak_adj)
        m = len(nodes)
        eval_grouped_ring = lambda p, _d=d, _cm=cand_mask_d, _nm=node_mask, _np=node_peers: (
            _grouped_continuous_loop_eliminations(_d, _cm, _nm, _np, p)
        )

        for s in range(m):
            if not strong_adj[s]:
                continue
            limit = max_depth if best_depth > max_depth else best_depth - 2
            if limit < 1:
                break

            dist_off = [-1] * m
            dist_on = [-1] * m
            parent_off = [-1] * m
            parent_on = [-1] * m

            dist_off[s] = 0
            frontier = [s]
            depth = 0
            found_for_s = False

            while frontier and depth < limit:
                # Odd depth: strong links OFF -> ON (frontier is strictly ascending)
                depth += 1
                next_on: list[int] = []
                cnl_revisit: list[int] = []
                cnl_revisit_seen: set[int] = set()
                weak_s = weak_set[s]
                for u in frontier:
                    for v in strong_adj[u]:
                        if dist_on[v] == -1:
                            dist_on[v] = depth
                            parent_on[v] = u
                            next_on.append(v)
                        elif (
                            depth >= 3
                            and v > s
                            and v in weak_s
                            and v not in cnl_revisit_seen
                        ):
                            cnl_revisit_seen.add(v)
                            cnl_revisit.append(v)

                if not next_on and not cnl_revisit:
                    break

                next_on.sort()
                endpoints = sorted(next_on + cnl_revisit) if cnl_revisit else next_on
                for t in endpoints:
                    if t < s:
                        continue
                    is_revisit = dist_on[t] != depth
                    if t > s and depth >= 3 and t in weak_s:
                        ring_res: tuple[list[int], tuple[tuple[int, int], ...]] | None = None
                        fast_simple_zero = False
                        if not is_revisit:
                            path = _reconstruct_path(s, t, parent_on, parent_off, depth)
                            if len(set(path)) == len(path):
                                ring_elims = eval_grouped_ring(path)
                                if ring_elims:
                                    ring_res = (path, ring_elims)
                                else:
                                    fast_simple_zero = True
                        if ring_res is None:
                            ring_res = _find_simple_ring_path(
                                s,
                                t,
                                depth,
                                dist_off,
                                dist_on,
                                strong_adj,
                                weak_adj,
                                eval_grouped_ring,
                            )
                        if ring_res is not None:
                            ring_path, ring_elims = ring_res
                            chain_str = _format_grouped_chain_path(
                                nodes, ring_path, closed=True
                            )
                            elim_str = ", ".join(
                                f"{cell_name(c)}!={ed}" for c, ed in ring_elims
                            )
                            best_depth = depth
                            best_step = Step(
                                tech=Tech.X_CHAIN,
                                tier=4,
                                eliminations=ring_elims,
                                detail=(
                                    f"Grouped X-Chain Continuous Loop d={d} "
                                    f"[len={depth + 1}] {chain_str} => {elim_str}"
                                ),
                            )
                            found_for_s = True
                            break
                        if is_revisit or fast_simple_zero:
                            continue

                    step = _grouped_x_chain_endpoint_step(
                        d,
                        cand_mask_d,
                        nodes,
                        node_mask,
                        node_peers,
                        s,
                        t,
                        depth,
                        lambda _t=t, _d=depth: _format_grouped_chain(
                            nodes, s, _t, parent_on, parent_off, _d
                        ),
                    )
                    if step is not None:
                        best_depth = depth
                        best_step = step
                        found_for_s = True
                        break

                if found_for_s or not next_on or depth + 1 >= limit:
                    break

                # Even depth: weak links ON -> OFF (next_on is strictly ascending)
                depth += 1
                next_off: list[int] = []
                for v in next_on:
                    for u in weak_adj[v]:
                        if dist_off[u] == -1:
                            dist_off[u] = depth
                            parent_off[u] = v
                            next_off.append(u)
                next_off.sort()
                frontier = next_off

    return best_step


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


def find_sue_de_coq(board: Board, aux: Tier4Aux) -> Step | None:
    """Detect classic & extended Sue de Coq (two-sector disjoint subsets, bit 27).

    Locked C++20 canonical enumeration order:
      - Box b in 0..8, intersecting line u in BOX_ROWS[b] + BOX_COLS[b]
      - Intersection subset I of size si in (2, 3) in lexicographic ascending cell order
      - Line rest & box rest strictly ascending 0..80; subset sizes 1 -> 2 -> 3,
        combinations in canonical lexicographic order
      - Nested scan: for L in L_list: for B in B_list
    """
    values = board.values
    cands = board.cands

    for b in range(9):
        box_cells = BOXES[b]
        for u in BOX_ROWS[b] + BOX_COLS[b]:
            inter = BOX_LINE_INTERSECTIONS[(b, u)]
            inter_empty = [c for c in inter if values[c] == 0]
            if len(inter_empty) < 2:
                continue

            inter_set = set(inter)
            line_cells = UNITS[u]
            line_rest = [c for c in line_cells if c not in inter_set and values[c] == 0]
            if not line_rest:
                continue
            box_rest = [c for c in box_cells if c not in inter_set and values[c] == 0]
            if not box_rest:
                continue

            for si in (2, 3):
                if len(inter_empty) < si:
                    continue
                for inter_sub in combinations(inter_empty, si):
                    c_i = 0
                    for c in inter_sub:
                        c_i |= cands[c]
                    if POPCOUNT[c_i] < si + 2:
                        continue

                    l_list: list[tuple[tuple[int, ...], int]] = []
                    for sl in (1, 2, 3):
                        if len(line_rest) < sl:
                            break
                        for l_sub in combinations(line_rest, sl):
                            c_l = 0
                            for c in l_sub:
                                c_l |= cands[c]
                            if (
                                (c_l & c_i) != 0
                                and POPCOUNT[c_l] >= sl + 1
                                and POPCOUNT[c_l & ~c_i] <= sl - 1
                            ):
                                l_list.append((l_sub, c_l))
                    if not l_list:
                        continue

                    b_list: list[tuple[tuple[int, ...], int]] = []
                    for sb in (1, 2, 3):
                        if len(box_rest) < sb:
                            break
                        for b_sub in combinations(box_rest, sb):
                            c_b = 0
                            for c in b_sub:
                                c_b |= cands[c]
                            if (
                                (c_b & c_i) != 0
                                and POPCOUNT[c_b] >= sb + 1
                                and POPCOUNT[c_b & ~c_i] <= sb - 1
                            ):
                                b_list.append((b_sub, c_b))
                    if not b_list:
                        continue

                    inter_sub_set = set(inter_sub)
                    for l_sub, c_l in l_list:
                        sl = len(l_sub)
                        for b_sub, c_b in b_list:
                            if (c_l & c_b) != 0:
                                continue
                            if POPCOUNT[c_i | c_l | c_b] != si + sl + len(b_sub):
                                continue

                            l_excl = inter_sub_set | set(l_sub)
                            b_excl = inter_sub_set | set(b_sub)
                            orphan = c_i & ~(c_l | c_b)
                            elim_set: set[tuple[int, int]] = set()

                            for c in line_cells:
                                if values[c] != 0:
                                    continue
                                if c not in l_excl:
                                    hit = cands[c] & c_l
                                    if hit:
                                        for d in DIGITS_OF[hit]:
                                            elim_set.add((c, d))
                                if orphan and c not in inter_sub_set:
                                    hit = cands[c] & orphan
                                    if hit:
                                        for d in DIGITS_OF[hit]:
                                            elim_set.add((c, d))

                            for c in box_cells:
                                if values[c] != 0:
                                    continue
                                if c not in b_excl:
                                    hit = cands[c] & c_b
                                    if hit:
                                        for d in DIGITS_OF[hit]:
                                            elim_set.add((c, d))
                                if orphan and c not in inter_sub_set:
                                    hit = cands[c] & orphan
                                    if hit:
                                        for d in DIGITS_OF[hit]:
                                            elim_set.add((c, d))

                            if elim_set:
                                elims = tuple(sorted(elim_set))
                                i_str = ",".join(cell_name(c) for c in inter_sub)
                                l_str = ",".join(cell_name(c) for c in l_sub)
                                b_str = ",".join(cell_name(c) for c in b_sub)
                                elim_str = ", ".join(
                                    f"{cell_name(c)}!={d}" for c, d in elims
                                )
                                return Step(
                                    tech=Tech.SUE_DE_COQ,
                                    tier=4,
                                    eliminations=elims,
                                    detail=(
                                        f"Sue de Coq b{b + 1}/{UNIT_NAMES[u]} "
                                        f"I=[{i_str}] L=[{l_str}] B=[{b_str}] => {elim_str}"
                                    ),
                                )

    return None


def find_als_xy_wing(board: Board, aux: Tier4Aux) -> Step | None:
    """Detect first canonical 3-ALS XY-Wing over pairwise-disjoint ALSs (bit 26).

    Canonical scan order: pivot C index k in 0..N-1, neighbor pairs (p1 < p2) in
    ascending rcc_adj[k] order (wing A index i < wing B index j). Valid targets
    include cells inside pivot C seeing all z-cells of both A and B.
    """
    als_list = aux.als_list()
    n_als = len(als_list)
    if n_als < 3:
        return None

    rcc_adj = aux.rcc_adj()
    cand_cells_mask = aux.graph().cand_cells_mask

    for k in range(n_als):
        nbrs = rcc_adj[k]
        n_nbrs = len(nbrs)
        if n_nbrs < 2:
            continue

        for p1 in range(n_nbrs):
            i, rcc_ac = nbrs[p1]
            a = als_list[i]
            a_cells = a.cells_mask
            a_peers = a.any_peer_mask
            a_cands = a.cand_mask
            a_dpeers = a.digit_peers

            for p2 in range(p1 + 1, n_nbrs):
                j, rcc_bc = nbrs[p2]
                b = als_list[j]
                b_cells = b.cells_mask
                if a_cells & b_cells:
                    continue
                # Lossless pruning #2: skip if no cell on the board can see both A and B
                if (a_peers & b.any_peer_mask) == 0:
                    continue
                if POPCOUNT[rcc_ac] == 1 and rcc_ac == rcc_bc:
                    continue
                common_ab = a_cands & b.cand_mask
                if common_ab == 0:
                    continue

                union_ab = a_cells | b_cells
                b_dpeers = b.digit_peers
                elim_set: set[tuple[int, int]] = set()
                z_hits: list[int] = []

                for z in DIGITS_OF[common_ab]:
                    z_bit = BIT[z]
                    rx = rcc_ac & ~z_bit
                    ry = rcc_bc & ~z_bit
                    if rx == 0 or ry == 0 or (POPCOUNT[rx] == 1 and rx == ry):
                        continue
                    target = a_dpeers[z] & b_dpeers[z] & ~union_ab & cand_cells_mask[z]
                    if target:
                        z_hits.append(z)
                        for c in _iter_cells_in_mask(target):
                            elim_set.add((c, z))

                if elim_set:
                    elims = tuple(sorted(elim_set))
                    c_als = als_list[k]
                    c_str = ",".join(cell_name(c) for c in c_als.cells)
                    a_str = ",".join(cell_name(c) for c in a.cells)
                    b_str = ",".join(cell_name(c) for c in b.cells)
                    z_str = ",".join(str(z) for z in z_hits)
                    elim_str = ", ".join(f"{cell_name(c)}!={d}" for c, d in elims)
                    return Step(
                        tech=Tech.ALS_XY_WING,
                        tier=4,
                        eliminations=elims,
                        detail=(
                            f"ALS-XY-Wing z={{{z_str}}} C=[{c_str}] "
                            f"A=[{a_str}] B=[{b_str}] => {elim_str}"
                        ),
                    )

    return None


Tier4Detector = Callable[[Board, Tier4Aux], Step | None]

TIER4_DETECTORS: tuple[Tier4Detector, ...] = (
    find_x_chain,
    find_grouped_x_chain,
    find_xy_chain,
    find_aic,
    find_als_xz,
    find_sue_de_coq,
    find_als_xy_wing,
)


def tier4_detectors(cfg: ScorerConfig | None = None) -> tuple[Tier4Detector, ...]:
    """Return Tier 4 detectors in canonical SCAN_ORDER."""
    return TIER4_DETECTORS

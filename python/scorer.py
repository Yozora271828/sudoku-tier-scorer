"""Main Greedy Reset Loop scorer, stall-count upgrade logic, and oracle hooks."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from board import Board, InvalidPuzzleError, solve_unique
from defs import OracleViolationError, ScorerConfig, ScoreResult, Step, Tech
from tables import BIT, cell_name
from techniques.tier1 import tier1_detectors
from techniques.tier2 import TIER2_DETECTORS
from techniques.tier3 import tier3_detectors
from techniques.tier4 import build_aux_views, tier4_detectors

logger = logging.getLogger(__name__)


def apply_upgrade(
    base_tier: int,
    stalls: Sequence[int],
    upgrade_thresh: Sequence[int],
) -> int:
    """Apply Design.md §3.2 stall-count upgrade guardrails.

    - Tier 1 never upgrades.
    - Tier 2..4 upgrade by at most +1 tier when stalls[base_tier] >= threshold.
    - Tier 5 stays 5.
    """
    if base_tier in (2, 3, 4) and stalls[base_tier] >= upgrade_thresh[base_tier]:
        return min(5, base_tier + 1)
    return base_tier


def _oracle_check(board: Board, step: Step, solution: Sequence[int]) -> None:
    """Verify strict positive progress and zero false placements/eliminations."""
    if not step.placements and not step.eliminations:
        raise OracleViolationError(
            f"No-op step emitted by {step.tech.name}: {step.detail}"
        )

    for cell, digit in step.placements:
        if board.values[cell] != 0:
            raise OracleViolationError(
                f"{step.tech.name} tried to place {digit} into non-empty "
                f"{cell_name(cell)} (has {board.values[cell]}): {step.detail}"
            )
        if not (board.cands[cell] & BIT[digit]):
            raise OracleViolationError(
                f"{step.tech.name} tried to place non-candidate {digit} in "
                f"{cell_name(cell)}: {step.detail}"
            )
        if solution[cell] != digit:
            raise OracleViolationError(
                f"Wrong placement by {step.tech.name} at {cell_name(cell)}: "
                f"placed {digit}, solution is {solution[cell]} ({step.detail})"
            )

    for cell, digit in step.eliminations:
        if board.values[cell] != 0:
            raise OracleViolationError(
                f"{step.tech.name} eliminated from filled {cell_name(cell)}: {step.detail}"
            )
        if not (board.cands[cell] & BIT[digit]):
            raise OracleViolationError(
                f"{step.tech.name} eliminated absent candidate {digit} at "
                f"{cell_name(cell)}: {step.detail}"
            )
        if solution[cell] == digit:
            raise OracleViolationError(
                f"False elimination by {step.tech.name} at {cell_name(cell)}: "
                f"removed true solution digit {digit} ({step.detail})"
            )


def _apply_step(board: Board, step: Step) -> tuple[bool, int]:
    """Apply placements and eliminations to board. Returns (consistent, cands_removed)."""
    ok = True
    for cell, digit in step.placements:
        if not board.place(cell, digit):
            ok = False
    removed = 0
    for cell, digit in step.eliminations:
        if board.eliminate(cell, digit):
            removed += 1
    if board.has_contradiction():
        ok = False
    return ok, removed


def _invalid_result(record_trace: bool) -> ScoreResult:
    return ScoreResult(
        final_tier=0,
        base_tier=0,
        stalls=(0, 0, 0, 0, 0, 0),
        technique_mask=0,
        fill_steps=0,
        elim_steps=0,
        cands_removed=0,
        solved=False,
        invalid=True,
        trace=() if record_trace else None,
    )


def score_puzzle(
    grid: Sequence[int],
    config: ScorerConfig | None = None,
    solution: Sequence[int] | None = None,
) -> ScoreResult:
    """Score an 81-cell puzzle using the Greedy Reset Loop (Design.md §2.2)."""
    cfg = config if config is not None else ScorerConfig()

    try:
        board = Board.from_grid(grid)
    except InvalidPuzzleError as exc:
        if cfg.debug_verify_with_oracle:
            raise
        logger.warning("Invalid puzzle skipped (unscored payload): %s", exc)
        return _invalid_result(cfg.record_trace)

    oracle_sol: Sequence[int] | None = None
    if cfg.debug_verify_with_oracle:
        oracle_sol = solution if solution is not None else solve_unique(grid)
        if oracle_sol is None:
            raise InvalidPuzzleError(
                "Puzzle has 0 or >=2 solutions; unique solution required in oracle mode"
            )

    t1_dets = tier1_detectors(cfg)
    t3_dets = tier3_detectors(cfg)
    t4_dets = tier4_detectors(cfg)
    stalls = [0, 0, 0, 0, 0, 0]
    base_tier = 1
    mask = 0
    fill_steps = 0
    elim_steps = 0
    cands_removed = 0
    trace: list[Step] | None = [] if cfg.record_trace else None

    while board.empty_cells > 0:
        # Phase 1: Tier 1 Fast Path
        step: Step | None = None
        for det in t1_dets:
            step = det(board)
            if step is not None:
                break

        # Phase 2: Slow Path (Tier 2 -> Tier 3 -> Lazy Aux + Tier 4)
        if step is None:
            for det in TIER2_DETECTORS:
                step = det(board)
                if step is not None:
                    break

        if step is None:
            for det in t3_dets:
                step = det(board)
                if step is not None:
                    break

        if step is None and t4_dets:
            aux = build_aux_views(board, cfg)
            for det4 in t4_dets:
                step = det4(board, aux)
                if step is not None:
                    break

        # Tier 5 Cutoff
        if step is None:
            base_tier = 5
            stalls[5] = 1
            mask |= 1 << Tech.TIER5_CUTOFF
            break

        if oracle_sol is not None:
            _oracle_check(board, step, oracle_sol)

        ok, removed = _apply_step(board, step)
        if not ok:
            if cfg.debug_verify_with_oracle:
                raise OracleViolationError(
                    f"Board contradiction after {step.tech.name}: {step.detail}"
                )
            logger.warning(
                "Board contradiction encountered during %s; returning unscored payload",
                step.tech.name,
            )
            return _invalid_result(cfg.record_trace)

        mask |= 1 << int(step.tech)
        if trace is not None:
            trace.append(step)

        if step.tier == 1:
            fill_steps += 1
        else:
            stalls[step.tier] += 1
            elim_steps += 1
            cands_removed += removed
            if step.tier > base_tier:
                base_tier = step.tier

    solved = board.empty_cells == 0
    if oracle_sol is not None and solved:
        if board.grid() != list(oracle_sol):
            raise OracleViolationError("Solved grid does not match unique oracle solution")

    final_tier = apply_upgrade(base_tier, stalls, cfg.upgrade_thresh)
    return ScoreResult(
        final_tier=final_tier,
        base_tier=base_tier,
        stalls=(stalls[0], stalls[1], stalls[2], stalls[3], stalls[4], stalls[5]),
        technique_mask=mask,
        fill_steps=fill_steps,
        elim_steps=elim_steps,
        cands_removed=cands_removed,
        solved=solved,
        invalid=False,
        trace=tuple(trace) if trace is not None else None,
    )

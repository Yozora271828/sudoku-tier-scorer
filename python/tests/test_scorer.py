"""Unit tests for python/scorer.py (upgrade rules, greedy loop, determinism, invalid input)."""

import pytest

from board import InvalidPuzzleError, solve_unique
from defs import ScorerConfig, Tech
from scorer import apply_upgrade, score_puzzle
from sdkb_io import parse_grid_str, validate_payload

# Pure Tier 1 (singles only) puzzle
EASY_TIER1 = (
    "530070000"
    "600195000"
    "098000060"
    "800060003"
    "400803001"
    "700020006"
    "060000280"
    "000419005"
    "000080079"
)

# Medium puzzle requiring Tier 2 (pointing/pairs) and solvable within Tiers 1-2
MEDIUM_TIER2 = (
    "000260701"
    "680070090"
    "190004500"
    "820100040"
    "004602900"
    "050003028"
    "009300074"
    "040050036"
    "703018000"
)

# Arto Inkala 2012 (requires Tier 5+ -> hits Tier 5 cutoff in Phase 1)
INKALA_2012 = (
    "800000000"
    "003600000"
    "070090200"
    "050007000"
    "000045700"
    "000100030"
    "001000068"
    "008500010"
    "090000400"
)


def test_upgrade_guardrails_table() -> None:
    th = (0, 0, 8, 5, 9, 0)
    assert ScorerConfig().upgrade_thresh == th
    # Tier 1 never upgrades even with arbitrary stalls
    assert apply_upgrade(1, (0, 99, 0, 0, 0, 0), th) == 1
    # Tier 2 threshold = 8 -> upgrades to 3 (never 4)
    assert apply_upgrade(2, (0, 0, 7, 0, 0, 0), th) == 2
    assert apply_upgrade(2, (0, 0, 8, 0, 0, 0), th) == 3
    assert apply_upgrade(2, (0, 0, 50, 0, 0, 0), th) == 3
    # Tier 3 threshold = 5 -> ignores lower-tier stalls[2]
    assert apply_upgrade(3, (0, 0, 20, 4, 0, 0), th) == 3
    assert apply_upgrade(3, (0, 0, 0, 5, 0, 0), th) == 4
    # Tier 4 threshold = 9 -> upgrades to 5
    assert apply_upgrade(4, (0, 0, 20, 10, 8, 0), th) == 4
    assert apply_upgrade(4, (0, 0, 0, 0, 9, 0), th) == 5
    # Tier 5 stays 5
    assert apply_upgrade(5, (0, 0, 0, 0, 0, 1), th) == 5


def test_score_easy_tier1_with_oracle() -> None:
    grid = parse_grid_str(EASY_TIER1)
    cfg = ScorerConfig(debug_verify_with_oracle=True, record_trace=True)
    res = score_puzzle(grid, config=cfg)

    assert res.solved is True
    assert res.invalid is False
    assert res.base_tier == 1
    assert res.final_tier == 1
    assert res.stalls == (0, 0, 0, 0, 0, 0)
    assert res.elim_steps == 0
    assert res.cands_removed == 0
    assert res.fill_steps == sum(1 for v in grid if v == 0)
    assert res.total_steps == res.fill_steps
    assert res.payload() == (1, 1, 0, res.technique_mask)
    validate_payload(res.payload())
    assert res.trace is not None and len(res.trace) == res.total_steps


def test_score_tier2_and_hidden_single_toggle() -> None:
    # A puzzle known to require at least one Tier 2 pointing/pair step
    t2_puzzle = parse_grid_str(
        "000000200"
        "080007090"
        "602000500"
        "070060000"
        "000901000"
        "000020040"
        "005000603"
        "090400070"
        "006000000"
    )
    assert solve_unique(t2_puzzle) is not None
    res1 = score_puzzle(t2_puzzle, ScorerConfig(debug_verify_with_oracle=True))
    res2 = score_puzzle(t2_puzzle, ScorerConfig(debug_verify_with_oracle=True))
    # Determinism: identical across consecutive runs
    assert res1 == res2
    assert res1.base_tier >= 2
    assert res1.elim_steps == sum(res1.stalls[2:5])
    assert res1.total_steps == res1.fill_steps + res1.elim_steps
    validate_payload(res1.payload())

    # hidden_single_first toggle runs cleanly with oracle
    grid_easy = parse_grid_str(EASY_TIER1)
    res_hs = score_puzzle(
        grid_easy,
        ScorerConfig(hidden_single_first=True, debug_verify_with_oracle=True),
    )
    assert res_hs.solved is True
    assert res_hs.base_tier == 1
    assert res_hs.technique_mask & (1 << Tech.HIDDEN_SINGLE)


def test_tier5_cutoff() -> None:
    grid = parse_grid_str(INKALA_2012)
    res = score_puzzle(grid, ScorerConfig(debug_verify_with_oracle=True))
    assert res.solved is False
    assert res.base_tier == 5
    assert res.final_tier == 5
    assert res.stalls[5] == 1
    assert res.technique_mask & (1 << Tech.TIER5_CUTOFF)
    assert res.payload() == (5, 5, 1, res.technique_mask)
    validate_payload(res.payload())


def test_invalid_puzzle_normal_vs_oracle() -> None:
    bad = [0] * 81
    bad[0] = 5
    bad[1] = 5  # duplicate in row 0

    # Normal mode: returns unscored all-zero payload without crashing
    res = score_puzzle(bad, ScorerConfig(debug_verify_with_oracle=False))
    assert res.invalid is True
    assert res.payload() == (0, 0, 0, 0)

    # Oracle mode: hard error
    with pytest.raises(InvalidPuzzleError):
        score_puzzle(bad, ScorerConfig(debug_verify_with_oracle=True))

    # Non-unique puzzle in oracle mode: hard error
    empty = [0] * 81
    with pytest.raises(InvalidPuzzleError):
        score_puzzle(empty, ScorerConfig(debug_verify_with_oracle=True))


def test_allow_uniqueness_flag_disables_ur() -> None:
    from techniques.tier3 import (
        find_bug_plus_one,
        find_unique_rectangle,
        tier3_detectors,
    )

    dets_on = tier3_detectors(ScorerConfig(allow_uniqueness=True))
    dets_off = tier3_detectors(ScorerConfig(allow_uniqueness=False))
    assert find_bug_plus_one in dets_on
    assert find_unique_rectangle in dets_on
    assert dets_on.index(find_bug_plus_one) + 1 == dets_on.index(find_unique_rectangle)
    assert find_bug_plus_one not in dets_off
    assert find_unique_rectangle not in dets_off


def test_slow_path_tier4_placement_accounting(monkeypatch: pytest.MonkeyPatch) -> None:
    import scorer
    from defs import Step

    grid = parse_grid_str(EASY_TIER1)
    sol = solve_unique(grid)
    assert sol is not None
    empty_cells = [i for i, v in enumerate(grid) if v == 0]
    target_cell = empty_cells[0]
    target_digit = sol[target_cell]

    emitted = False

    def fake_t4_placement(_board, _aux):
        nonlocal emitted
        if not emitted:
            emitted = True
            return Step(
                tech=Tech.X_CHAIN,
                tier=4,
                placements=((target_cell, target_digit),),
                detail="synthetic self-confirming Tier 4 placement",
            )
        return None

    monkeypatch.setattr(scorer, "tier1_detectors", lambda _cfg: ())
    monkeypatch.setattr(scorer, "TIER2_DETECTORS", ())
    monkeypatch.setattr(scorer, "tier3_detectors", lambda _cfg: ())
    monkeypatch.setattr(scorer, "tier4_detectors", lambda _cfg: (fake_t4_placement,))

    res = scorer.score_puzzle(
        grid,
        ScorerConfig(debug_verify_with_oracle=True, record_trace=True),
    )
    assert res.solved is False
    assert res.base_tier == 5  # hits cutoff after the single fake placement
    assert res.stalls[4] == 1
    assert res.stalls[5] == 1
    assert res.fill_steps == 0  # Tier 4 placement MUST NOT increment fill_steps
    assert res.elim_steps == 1  # preserves elim_steps == sum(stalls[2:5])
    assert res.cands_removed == 0
    assert res.technique_mask & (1 << Tech.X_CHAIN)
    assert res.technique_mask & (1 << Tech.TIER5_CUTOFF)


def test_slow_path_tier4_placement_completes_last_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scorer
    from defs import Step

    # Build a puzzle with exactly 1 empty cell so Tier 4 placement solves the board
    full = solve_unique(parse_grid_str(EASY_TIER1))
    assert full is not None
    one_hole = list(full)
    hole_digit = one_hole[0]
    one_hole[0] = 0

    def fake_last_placement(_board, _aux):
        return Step(
            tech=Tech.AIC,
            tier=4,
            placements=((0, hole_digit),),
            detail="synthetic final-cell Tier 4 placement",
        )

    monkeypatch.setattr(scorer, "tier1_detectors", lambda _cfg: ())
    monkeypatch.setattr(scorer, "TIER2_DETECTORS", ())
    monkeypatch.setattr(scorer, "tier3_detectors", lambda _cfg: ())
    monkeypatch.setattr(scorer, "tier4_detectors", lambda _cfg: (fake_last_placement,))

    res = scorer.score_puzzle(one_hole, ScorerConfig(debug_verify_with_oracle=True))
    assert res.solved is True
    assert res.base_tier == 4
    assert res.final_tier == 4
    assert res.stalls[4] == 1
    assert res.fill_steps == 0
    assert res.elim_steps == 1
    assert res.cands_removed == 0
    assert res.technique_mask == (1 << Tech.AIC)

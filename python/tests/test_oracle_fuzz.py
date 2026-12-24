"""Oracle fuzz test on real .sdkb shards (skipped automatically if ../data is absent)."""

import random
from pathlib import Path

import pytest

from defs import ScorerConfig, Tech
from scorer import score_puzzle
from sdkb_io import iter_records, parse_grid_str

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MIXED_SHARD = DATA_DIR / "phase2_bank_002.sdkb"
ROYLE17_SHARD = DATA_DIR / "royle17_puzzle_dedup.sdkb"


@pytest.mark.slow
@pytest.mark.skipif(not MIXED_SHARD.is_file(), reason="Real .sdkb shard not present in ../data")
def test_oracle_fuzz_500_mixed() -> None:
    records = list(iter_records(MIXED_SHARD))
    rng = random.Random(1)
    sample = rng.sample(records, min(500, len(records)))

    cfg = ScorerConfig(debug_verify_with_oracle=True)
    mode_b_total = 0
    mode_b_le2 = 0

    for rec in sample:
        res = score_puzzle(rec.cells, config=cfg)
        assert not res.invalid
        assert 1 <= res.base_tier <= 5
        assert 1 <= res.final_tier <= 5
        assert res.elim_steps == sum(res.stalls[2:5])
        assert res.total_steps == res.fill_steps + res.elim_steps

        if rec.is_minimal == 0 and 32 <= rec.clues <= 36:
            mode_b_total += 1
            if res.final_tier <= 2:
                mode_b_le2 += 1

    assert mode_b_total > 0
    # Soft sanity check: Mode B puzzles should predominantly be Tier 1 or Tier 2
    assert mode_b_le2 / mode_b_total >= 0.85


@pytest.mark.slow
@pytest.mark.skipif(
    not (MIXED_SHARD.is_file() and ROYLE17_SHARD.is_file()),
    reason="Real Mode A / Royle 17 .sdkb shards not present in ../data",
)
def test_phase2_oracle_fuzz_2000_and_tier3_coverage() -> None:
    mode_a_records = [
        r for r in iter_records(MIXED_SHARD) if r.is_minimal == 1 and 22 <= r.clues <= 29
    ]
    royle_records = list(iter_records(ROYLE17_SHARD))

    rng = random.Random(1)
    sample = rng.sample(mode_a_records, min(1000, len(mode_a_records))) + rng.sample(
        royle_records, min(1000, len(royle_records))
    )
    assert len(sample) == 2000

    cfg = ScorerConfig(debug_verify_with_oracle=True)
    combined_mask = 0
    for rec in sample:
        res = score_puzzle(rec.cells, config=cfg)
        assert not res.invalid
        assert 1 <= res.base_tier <= 5
        assert 1 <= res.final_tier <= 5
        assert res.elim_steps == sum(res.stalls[2:5])
        assert res.total_steps == res.fill_steps + res.elim_steps
        combined_mask |= res.technique_mask

    # Verify all non-quad Tier 3 bits (9, 12..20) are exercised in the 2,000-puzzle sample.
    # Quads and Jellyfish are mathematically rare after lower techniques: NAKED_QUAD (10) is
    # verified explicitly on a real Mode A puzzle below; HIDDEN_QUAD (11) and JELLYFISH (21)
    # are covered by unit tests.
    expected_bits = (9, 12, 13, 14, 15, 16, 17, 18, 19, 20)
    missing_bits = [b for b in expected_bits if not (combined_mask & (1 << b))]
    assert missing_bits == [], f"Tier 3 bits not exercised in 2,000 puzzles: {missing_bits}"

    # Verify real NAKED_QUAD (bit 10) reachability on phase2_bank_002.sdkb record #436
    rec_436 = next(r for r in iter_records(MIXED_SHARD) if r.index == 436)
    res_436 = score_puzzle(rec_436.cells, config=cfg)
    assert res_436.technique_mask & (1 << 10)
    assert res_436.stalls[3] >= 1


@pytest.mark.slow
@pytest.mark.skipif(
    not (MIXED_SHARD.is_file() and ROYLE17_SHARD.is_file()),
    reason="Real Mode A / Mode B / Royle 17 .sdkb shards not present in ../data",
)
def test_phase3_oracle_fuzz_3000_stratified_and_tier4_coverage() -> None:
    mixed = list(iter_records(MIXED_SHARD))
    mode_b_records = [r for r in mixed if r.is_minimal == 0 and 32 <= r.clues <= 36]
    mode_a_records = [r for r in mixed if r.is_minimal == 1 and 22 <= r.clues <= 29]
    royle_records = list(iter_records(ROYLE17_SHARD))

    rng = random.Random(1)
    sample = (
        rng.sample(mode_b_records, min(500, len(mode_b_records)))
        + rng.sample(mode_a_records, min(1500, len(mode_a_records)))
        + rng.sample(royle_records, min(1000, len(royle_records)))
    )
    assert len(sample) == 3000

    cfg = ScorerConfig(debug_verify_with_oracle=True)
    combined_mask = 0
    for rec in sample:
        res = score_puzzle(rec.cells, config=cfg)
        assert not res.invalid
        assert 1 <= res.base_tier <= 5
        assert 1 <= res.final_tier <= 5
        assert res.elim_steps == sum(res.stalls[2:5])
        assert res.total_steps == res.fill_steps + res.elim_steps
        combined_mask |= res.technique_mask

    # Verify all required Tier 4 bits (22..26) and Tier 5 Cutoff (31) are exercised
    expected_bits = (22, 23, 24, 25, 26, 31)
    missing_bits = [b for b in expected_bits if not (combined_mask & (1 << b))]
    assert missing_bits == [], f"Tier 4/5 bits not exercised in 3,000 puzzles: {missing_bits}"

    # Determinism check on a 50-puzzle slice
    for rec in sample[:50]:
        r1 = score_puzzle(rec.cells, config=cfg)
        r2 = score_puzzle(rec.cells, config=cfg)
        assert r1 == r2


def test_outlier_low_se_regression_puzzles_with_oracle() -> None:
    """Regression suite for the 5 low-SE (4.3-4.6) puzzles from 40k_test.sdkb."""
    cfg = ScorerConfig(debug_verify_with_oracle=True, record_trace=True)

    # orig_idx=20522 (SE 4.3): resolved by Finned Swordfish (bit 20) at Tier 3
    r20522 = score_puzzle(
        parse_grid_str(
            "900000007008000600070806040003000800020080050060405020090060030000502000082010560"
        ),
        config=cfg,
    )
    assert r20522.solved is True
    assert r20522.base_tier == 3
    assert r20522.technique_mask & (1 << Tech.FINNED_X_WING)
    assert any("Swordfish" in st.detail for st in (r20522.trace or ()))

    # orig_idx=22852 (SE 4.5): resolved by Finned X-Wing & Finned Swordfish (bit 20) at base Tier 3
    r22852 = score_puzzle(
        parse_grid_str(
            "050700009000892570000003008008300050004000800070001200700400000061258000400007080"
        ),
        config=cfg,
    )
    assert r22852.solved is True
    assert r22852.base_tier == 3
    assert r22852.technique_mask & (1 << Tech.FINNED_X_WING)
    assert any("Finned X-Wing" in st.detail for st in (r22852.trace or ()))

    # orig_idx=26996 (SE 4.3): resolved by Sashimi X-Wing (bit 20) at Tier 3
    r26996 = score_puzzle(
        parse_grid_str(
            "015209670000060000000501000400000007600010008009020500000030000001000700092050130"
        ),
        config=cfg,
    )
    assert r26996.solved is True
    assert r26996.base_tier == 3
    assert r26996.technique_mask & (1 << Tech.FINNED_X_WING)
    assert any("Sashimi X-Wing" in st.detail for st in (r26996.trace or ()))

    # orig_idx=29194 (SE 4.6): resolved by UR Type 3 (bit 9) at Tier 3; gated by allow_uniqueness
    grid_29194 = parse_grid_str(
        "140780000700209000006040000800090060500803004030070009000050200000902008000017045"
    )
    r29194 = score_puzzle(grid_29194, config=cfg)
    assert r29194.solved is True
    assert r29194.base_tier == 3
    assert r29194.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)
    assert any("UR Type 3" in st.detail for st in (r29194.trace or ()))

    r29194_no_ur = score_puzzle(
        grid_29194,
        config=ScorerConfig(allow_uniqueness=False, debug_verify_with_oracle=True),
    )
    assert not (r29194_no_ur.technique_mask & (1 << Tech.UNIQUE_RECTANGLE))

    # orig_idx=25192 (SE 4.6): now solved cleanly at base_tier=3 via 6-Cell Unique Loop Type 2!
    grid_25192 = parse_grid_str(
        "006300500200600080400010006007080300601000807003060400900040008060001003004006100"
    )
    r25192 = score_puzzle(grid_25192, config=cfg)
    assert r25192.solved is True
    assert r25192.base_tier == 3
    assert r25192.technique_mask & (1 << Tech.FINNED_X_WING)
    assert r25192.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)
    assert any("Unique Loop (6) Type 2" in st.detail for st in (r25192.trace or ()))

    # --no-uniqueness gate disables 6-Cell Unique Loop as well
    r25192_no_ur = score_puzzle(
        grid_25192,
        config=ScorerConfig(allow_uniqueness=False, debug_verify_with_oracle=True),
    )
    assert not (r25192_no_ur.technique_mask & (1 << Tech.UNIQUE_RECTANGLE))


def test_cnl_wxyz_and_extended_ur_regressions_with_oracle() -> None:
    """Oracle regressions for real puzzles exercising WXYZ-Wing, Hidden UR, UR Type 5, and CNL."""
    cfg = ScorerConfig(debug_verify_with_oracle=True, record_trace=True)

    # Exercises both WXYZ-Wing (bit 19) and Hidden UR (bit 9) -> solves at base_tier=3
    r_wxyz_hur = score_puzzle(
        parse_grid_str(
            "051300840000008000300049560000090310000080000023060000037610008000900000014002690"
        ),
        config=cfg,
    )
    assert r_wxyz_hur.solved is True
    assert r_wxyz_hur.base_tier == 3
    assert r_wxyz_hur.technique_mask & (1 << Tech.XYZ_WING)
    assert r_wxyz_hur.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)
    assert any("WXYZ-Wing" in st.detail for st in (r_wxyz_hur.trace or ()))
    assert any("Hidden UR" in st.detail for st in (r_wxyz_hur.trace or ()))

    # Exercises UR Type 5 (3-roof, bit 9)
    r_ur5 = score_puzzle(
        parse_grid_str(
            "032060000000800021100000700000070203003925800706030000001000002690004000000010490"
        ),
        config=cfg,
    )
    assert r_ur5.solved is True
    assert r_ur5.technique_mask & (1 << Tech.UNIQUE_RECTANGLE)
    assert any("UR Type 5" in st.detail for st in (r_ur5.trace or ()))

    # Exercises AIC Continuous Nice Loop (multi-elim peer + same-cell in one step)
    r_cnl = score_puzzle(
        parse_grid_str(
            "040010050900406002000080000004501300801090506050000020300907008000148000000000000"
        ),
        config=cfg,
    )
    assert r_cnl.solved is True
    assert r_cnl.final_tier == 4
    assert r_cnl.technique_mask & (1 << Tech.AIC)
    assert any(
        "Continuous Loop" in st.detail and len(st.eliminations) >= 2
        for st in (r_cnl.trace or ())
    )


def test_grouped_x_chain_outlier_regressions_with_oracle() -> None:
    """Oracle regression suite for the 5 low-SE (<7.0) Tier 5 cutoff puzzles broken by Grouped X-Chain."""
    cfg = ScorerConfig(debug_verify_with_oracle=True, record_trace=True)

    # Three SE 5.7 diabolical puzzles previously hitting TIER5_CUTOFF -> now solved at base_tier=4
    solved_cases = [
        (
            "34314",
            "200050007570000031006000400000601000100905006005020900060203050780509062000000000",
        ),
        (
            "37551",
            "050300409000007050400065021500000900097000130006000005960570003030400000705009040",
        ),
        (
            "38895",
            "072080310300060007006000200208010603000903000007020100000648000080090030100030008",
        ),
    ]
    for label, grid_str in solved_cases:
        res = score_puzzle(parse_grid_str(grid_str), config=cfg)
        assert res.solved is True, f"Expected {label} to solve via Grouped X-Chain"
        assert res.base_tier == 4, f"Expected {label} base_tier=4, got {res.base_tier}"
        assert res.technique_mask & (1 << Tech.X_CHAIN)
        assert any("Grouped X-Chain" in st.detail for st in (res.trace or ()))

    # orig_idx=30056 (SE 6.2): advances via Grouped X-Chain with 0 oracle violations
    r30056 = score_puzzle(
        parse_grid_str(
            "000003600001700200809600070200090000004000500000020004040001308006008100005400000"
        ),
        config=cfg,
    )
    assert r30056.technique_mask & (1 << Tech.X_CHAIN)
    assert any("Grouped X-Chain" in st.detail for st in (r30056.trace or ()))

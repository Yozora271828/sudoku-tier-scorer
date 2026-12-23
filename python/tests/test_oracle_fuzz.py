"""Oracle fuzz test on real .sdkb shards (skipped automatically if ../data is absent)."""

import random
from pathlib import Path

import pytest

from defs import ScorerConfig
from scorer import score_puzzle
from sdkb_io import iter_records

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

    # Verify all non-quad Tier 3 bits (9, 12..19) are exercised in the 2,000-puzzle sample.
    # Quads are mathematically rare after lower subsets: NAKED_QUAD (10) is verified explicitly
    # on a real Mode A puzzle below, and HIDDEN_QUAD (11) requires a 9-empty-cell unit to avoid
    # being shadowed by a complementary Naked Single/Pair/Triple/Quad (covered in unit tests).
    expected_bits = (9, 12, 13, 14, 15, 16, 17, 18, 19)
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

    # Verify all MVP Tier 4 bits (22..25) and Tier 5 Cutoff (31) are exercised
    expected_bits = (22, 23, 24, 25, 31)
    missing_bits = [b for b in expected_bits if not (combined_mask & (1 << b))]
    assert missing_bits == [], f"Tier 4/5 bits not exercised in 3,000 puzzles: {missing_bits}"

    # Determinism check on a 50-puzzle slice
    for rec in sample[:50]:
        r1 = score_puzzle(rec.cells, config=cfg)
        r2 = score_puzzle(rec.cells, config=cfg)
        assert r1 == r2

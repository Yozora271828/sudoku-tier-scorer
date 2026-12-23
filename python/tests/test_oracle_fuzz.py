"""Oracle fuzz test on real .sdkb shards (skipped automatically if ../data is absent)."""

import random
from pathlib import Path

import pytest

from defs import ScorerConfig
from scorer import score_puzzle
from sdkb_io import iter_records

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MIXED_SHARD = DATA_DIR / "phase2_bank_002.sdkb"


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

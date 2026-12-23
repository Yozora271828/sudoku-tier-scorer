"""Parity and integrity tests against the frozen golden_2000 contract."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from calibrate import GOLDEN_CSV_COLUMNS, REACHABLE_MVP_BITS
from defs import ScorerConfig, Tech
from scorer import score_puzzle
from sdkb_io import iter_records, read_header, validate_file

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"
GOLDEN_SDKB = GOLDEN_DIR / "golden_2000.sdkb"
GOLDEN_CSV = GOLDEN_DIR / "golden_2000_expected.csv"
GOLDEN_META = GOLDEN_DIR / "golden_2000.meta.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _score_to_row(rec_index: int, minlex_hash: int, clues: int, is_minimal: int, cells) -> list[str]:
    cfg = ScorerConfig(debug_verify_with_oracle=True)
    res = score_puzzle(cells, config=cfg)
    assert not res.invalid
    return [
        str(rec_index),
        f"{minlex_hash:016x}",
        str(clues),
        str(is_minimal),
        str(res.base_tier),
        str(res.final_tier),
        str(res.stalls[2]),
        str(res.stalls[3]),
        str(res.stalls[4]),
        str(res.total_steps),
        str(res.fill_steps),
        str(res.elim_steps),
        str(res.cands_removed),
        f"{res.technique_mask:08x}",
    ]


def test_golden_sdkb_integrity_and_sha256() -> None:
    assert GOLDEN_SDKB.is_file()
    assert GOLDEN_CSV.is_file()
    assert GOLDEN_META.is_file()

    assert validate_file(GOLDEN_SDKB) == []
    hdr = read_header(GOLDEN_SDKB)
    assert hdr.version == 1
    assert hdr.dedup_mode == 0
    assert hdr.flags == 0x01
    assert hdr.record_count == 2000

    for rec in iter_records(GOLDEN_SDKB):
        assert rec.payload == (0, 0, 0, 0)

    csv_raw = GOLDEN_CSV.read_bytes()
    assert b"\r" not in csv_raw, "golden_2000_expected.csv must use strict LF line endings"

    meta = json.loads(GOLDEN_META.read_text(encoding="utf-8"))
    assert meta["record_count"] == 2000
    assert meta["dedup_mode"] == 0
    assert meta["csv_columns"] == GOLDEN_CSV_COLUMNS
    assert tuple(meta["scorer_config"]["upgrade_thresh"]) == ScorerConfig().upgrade_thresh
    assert _sha256_file(GOLDEN_SDKB) == meta["sha256_sdkb"]
    assert hashlib.sha256(csv_raw).hexdigest() == meta["sha256_expected_csv"]


def test_golden_parity_smoke_slice() -> None:
    with GOLDEN_CSV.open("r", newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        assert header == GOLDEN_CSV_COLUMNS
        expected_rows = list(reader)
    assert len(expected_rows) == 2000

    # Pick 5 records from each final_tier (1..5) for a deterministic 25-puzzle smoke slice
    chosen: dict[int, None] = {}
    for tier in range(1, 6):
        hits = [int(r[0]) for r in expected_rows if int(r[5]) == tier]
        assert len(hits) >= 5
        for idx in hits[:5]:
            chosen[idx] = None
    assert len(chosen) == 25

    for rec in iter_records(GOLDEN_SDKB):
        if rec.index in chosen:
            actual = _score_to_row(
                rec.index, rec.minlex_hash, rec.clues, rec.is_minimal, rec.cells
            )
            assert actual == expected_rows[rec.index], f"Mismatch at record {rec.index}"


@pytest.mark.slow
def test_golden_2000_full_parity_and_determinism() -> None:
    expected_bytes = GOLDEN_CSV.read_bytes()
    meta = json.loads(GOLDEN_META.read_text(encoding="utf-8"))
    cfg = ScorerConfig(debug_verify_with_oracle=True)

    rows: list[list[str]] = []
    combined_mask = 0
    hard_subset = []

    for rec in iter_records(GOLDEN_SDKB):
        res = score_puzzle(rec.cells, config=cfg)
        assert not res.invalid
        assert res.elim_steps == sum(res.stalls[2:5])
        assert res.total_steps == res.fill_steps + res.elim_steps
        combined_mask |= res.technique_mask
        if res.final_tier >= 3 and len(hard_subset) < 50:
            hard_subset.append((rec.cells, res))
        rows.append(
            [
                str(rec.index),
                f"{rec.minlex_hash:016x}",
                str(rec.clues),
                str(rec.is_minimal),
                str(res.base_tier),
                str(res.final_tier),
                str(res.stalls[2]),
                str(res.stalls[3]),
                str(res.stalls[4]),
                str(res.total_steps),
                str(res.fill_steps),
                str(res.elim_steps),
                str(res.cands_removed),
                f"{res.technique_mask:08x}",
            ]
        )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(GOLDEN_CSV_COLUMNS)
    writer.writerows(rows)
    actual_bytes = buf.getvalue().encode("utf-8")

    assert actual_bytes == expected_bytes
    assert hashlib.sha256(actual_bytes).hexdigest() == meta["sha256_expected_csv"]

    missing_bits = [b for b in REACHABLE_MVP_BITS if not (combined_mask & (1 << int(Tech(b))))]
    assert missing_bits == []

    # Second-run determinism check on 50 Tier 3-5 puzzles
    assert len(hard_subset) == 50
    for cells, first_res in hard_subset:
        assert score_puzzle(cells, config=cfg) == first_res

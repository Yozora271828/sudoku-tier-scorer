"""Command-line interface for sudoku-tier-scorer (Python prototype)."""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

from board import solve_unique
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    iter_records,
    read_header,
    score_copy_out,
    validate_file,
)


def classify_source_mode(clues: int, is_minimal: int) -> str:
    """Classify a .sdkb record into Mode B, Mode A, Low-Clue, or Other."""
    if is_minimal == 0 and 32 <= clues <= 36:
        return "Mode B (Easy 32-36)"
    if is_minimal == 1 and clues <= 21:
        return "Low-Clue (<=21)"
    if is_minimal == 1 and 22 <= clues <= 29:
        return "Mode A (Minimal 22-29)"
    return "Other"


def cmd_info(args: argparse.Namespace) -> int:
    path = Path(args.file)
    hdr = read_header(path)
    errors = validate_file(path)

    clues_hist: Counter[int] = Counter()
    minimal_hist: Counter[int] = Counter()
    mode_hist: Counter[str] = Counter()
    tier_hist: Counter[int] = Counter()

    for rec in iter_records(path):
        clues_hist[rec.clues] += 1
        minimal_hist[rec.is_minimal] += 1
        mode_hist[classify_source_mode(rec.clues, rec.is_minimal)] += 1
        tier_hist[rec.payload[0]] += 1

    dedup_name = "Solution (0)" if hdr.dedup_mode == 0 else "Puzzle (1)"
    print(f"File         : {path}")
    print(f"Size         : {path.stat().st_size:,} bytes")
    print(f"Header       : v{hdr.version}, dedup_mode={dedup_name}, flags={hdr.flags:#04x}")
    print(f"Records      : {hdr.record_count:,}")
    print(f"Validation   : {'OK' if not errors else f'FAILED ({len(errors)} errors)'}")
    for err in errors[:10]:
        print(f"  ! {err}")

    if hdr.record_count > 0:
        print(f"is_minimal   : 0={minimal_hist[0]:,}, 1={minimal_hist[1]:,}")
        print(f"Clues range  : {min(clues_hist)}..{max(clues_hist)}")
        print("Source modes :")
        for k, v in sorted(mode_hist.items()):
            print(f"  {k:<24}: {v:,}")
        print("Difficulty tier (byte 51):")
        for k, v in sorted(tier_hist.items()):
            label = "unscored" if k == 0 else f"Tier {k}"
            print(f"  {label:<12}: {v:,}")

    return 0 if not errors else 1


def cmd_selfcheck(args: argparse.Namespace) -> int:
    path = Path(args.file)
    hdr = read_header(path)
    if hdr.record_count == 0:
        print("Shard has 0 records; nothing to selfcheck.")
        return 0

    records = list(iter_records(path))
    n = min(args.n, len(records))
    rng = random.Random(args.seed)
    sample_indices = sorted(rng.sample(range(len(records)), n))

    # 1. Solve N random puzzles uniquely
    failed = 0
    for idx in sample_indices:
        rec = records[idx]
        sol = solve_unique(rec.cells)
        if sol is None:
            print(f"FAIL: record {idx} does not have a unique solution")
            failed += 1
            continue
        # Confirm every given clue is preserved in solution
        for c, v in enumerate(rec.cells):
            if v != 0 and sol[c] != v:
                print(f"FAIL: record {idx} solution mismatches clue at cell {c}")
                failed += 1
                break

    print(f"Oracle solve : {n - failed}/{n} uniquely solved (seed={args.seed})")
    if failed > 0:
        return 1

    # 2. Round-trip copy-out verifying header + bytes 0..50 are bit-for-bit identical
    dummy_payload = (1, 1, 0, 0x00000007)
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "roundtrip.sdkb"
        written = score_copy_out(path, out_path, lambda _r: dummy_payload)
        assert written == hdr.record_count

        orig_bytes = path.read_bytes()
        new_bytes = out_path.read_bytes()
        assert len(orig_bytes) == len(new_bytes), "Round-trip file size mismatch"
        assert orig_bytes[:HEADER_SIZE] == new_bytes[:HEADER_SIZE], "Header modified!"

        for i in range(hdr.record_count):
            base = HEADER_SIZE + i * RECORD_SIZE
            if orig_bytes[base : base + PAYLOAD_OFFSET] != new_bytes[base : base + PAYLOAD_OFFSET]:
                print(f"FAIL: record {i} bytes 0..50 modified during round-trip!")
                return 1

        val_errors = validate_file(out_path)
        if val_errors:
            print(f"FAIL: round-trip output failed validate_file: {val_errors[:5]}")
            return 1

    print(
        f"Round-trip   : PASS ({hdr.record_count:,} records; header + bytes 0..50 bit-identical)"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sudoku-tier-scorer",
        description="Offline Sudoku Tier-Based Difficulty Scorer (Python prototype)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_info = sub.add_parser("info", help="Inspect a .sdkb shard")
    p_info.add_argument("file", help="Path to .sdkb shard")
    p_info.set_defaults(func=cmd_info)

    p_sc = sub.add_parser(
        "selfcheck",
        help="Phase 0 gate: uniquely solve N random puzzles & verify .sdkb round-trip",
    )
    p_sc.add_argument("file", help="Path to .sdkb shard")
    p_sc.add_argument("--n", type=int, default=100, help="Number of puzzles to sample")
    p_sc.add_argument("--seed", type=int, default=1, help="Random seed")
    p_sc.set_defaults(func=cmd_selfcheck)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

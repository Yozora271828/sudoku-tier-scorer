"""CLI for sudoku-tier-scorer (Phase 0: info, selfcheck)."""

from __future__ import annotations

import argparse
import os
import random
import sys
import tempfile
import time
from collections import Counter

from board import is_valid_solution, solve_unique
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    iter_records,
    read_sdkb,
    score_copy_out,
    validate_file,
)


def cmd_info(args: argparse.Namespace) -> int:
    path = args.input
    problems = validate_file(path)
    hdr, recs = read_sdkb(path)

    dedup_name = "Solution (0)" if hdr.dedup_mode == 0 else "Puzzle (1)"
    mode_b = sum(1 for r in recs if r.is_mode_b)
    minimal = sum(1 for r in recs if r.is_minimal == 1)
    other_non_min = len(recs) - minimal - mode_b
    scored = sum(1 for r in recs if r.payload != (0, 0, 0, 0))
    clues_hist = Counter(r.clues for r in recs)
    tier_hist = Counter(r.payload[0] for r in recs)

    print(f"File:         {path}")
    print(f"Size:         {os.path.getsize(path):,} bytes")
    print(f"Header:       version={hdr.version}, dedup_mode={dedup_name}, flags=0x{hdr.flags:02x}")
    print(f"Records:      {hdr.record_count:,} (scored: {scored:,})")
    print(f"Provenance:   minimal={minimal:,}, mode_b(non-min 32..36)={mode_b:,}, other_non_min={other_non_min:,}")
    if clues_hist:
        min_c, max_c = min(clues_hist), max(clues_hist)
        print(f"Clues range:  {min_c}..{max_c}")
        if args.hist:
            for c in sorted(clues_hist):
                print(f"  clues={c:2d}: {clues_hist[c]:,}")
    if scored:
        print("Tier counts:  " + ", ".join(f"T{t}={tier_hist[t]}" for t in sorted(tier_hist)))

    if problems:
        print(f"VALIDATION FAILED ({len(problems)} issue(s)):")
        for p in problems[:20]:
            print(f"  - {p}")
        return 1
    print("Validation:   OK (all SDKB_FORMAT §6.2 checks passed)")
    return 0


def cmd_selfcheck(args: argparse.Namespace) -> int:
    path = args.input
    t0 = time.perf_counter()

    problems = validate_file(path)
    if problems:
        print(f"Validation failed ({len(problems)} issues): {problems[0]}", file=sys.stderr)
        return 1

    hdr, recs = read_sdkb(path)
    if hdr.record_count == 0:
        print("Empty .sdkb file (0 records) — header OK.")
        return 0

    n = min(args.n, hdr.record_count)
    rng = random.Random(args.seed)
    indices = sorted(rng.sample(range(hdr.record_count), n))

    solve_t0 = time.perf_counter()
    for idx in indices:
        rec = recs[idx]
        sol = solve_unique(rec.cells)
        if sol is None or not is_valid_solution(sol):
            print(f"FAIL: record {idx} does not have a valid unique solution", file=sys.stderr)
            return 1
    solve_ms = (time.perf_counter() - solve_t0) * 1000.0

    # Round-trip copy-out test with dummy payloads: bytes 0..50 + header must stay bit-identical.
    with open(path, "rb") as f:
        orig_bytes = f.read()

    dummy_updates: dict[int, tuple[int, int, int, int]] = {
        idx: (1 + (idx % 5), 1 + (idx % 5), idx & 0xFFFF, (0xA5A50000 | (idx & 0xFFFF)))
        for idx in indices
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = os.path.join(tmpdir, "roundtrip.sdkb")
        score_copy_out(path, out_path, lambda r: dummy_updates.get(r.index))

        rt_problems = validate_file(out_path)
        if rt_problems:
            print(f"FAIL: round-trip output failed validation: {rt_problems[0]}", file=sys.stderr)
            return 1

        with open(out_path, "rb") as f:
            new_bytes = f.read()

        if len(new_bytes) != len(orig_bytes):
            print("FAIL: round-trip file size changed", file=sys.stderr)
            return 1
        if new_bytes[:HEADER_SIZE] != orig_bytes[:HEADER_SIZE]:
            print("FAIL: header bytes modified during round-trip", file=sys.stderr)
            return 1

        for i in range(hdr.record_count):
            off = HEADER_SIZE + i * RECORD_SIZE
            if new_bytes[off : off + PAYLOAD_OFFSET] != orig_bytes[off : off + PAYLOAD_OFFSET]:
                print(f"FAIL: generator-owned bytes [0..50] modified in record {i}", file=sys.stderr)
                return 1
            if i not in dummy_updates:
                if new_bytes[off : off + RECORD_SIZE] != orig_bytes[off : off + RECORD_SIZE]:
                    print(f"FAIL: untouched record {i} changed", file=sys.stderr)
                    return 1

        # Verify dummy payloads read back accurately
        rt_recs = list(iter_records(out_path))
        for idx, expected in dummy_updates.items():
            if rt_recs[idx].payload != expected:
                print(f"FAIL: payload mismatch in record {idx}: {rt_recs[idx].payload} != {expected}", file=sys.stderr)
                return 1

    total_ms = (time.perf_counter() - t0) * 1000.0
    print(
        f"SELFCHECK PASSED: {path}\n"
        f"  Validated {hdr.record_count:,} records (§6.2)\n"
        f"  Solved {n}/{n} sampled puzzles uniquely in {solve_ms:.1f} ms ({solve_ms / n:.2f} ms/puzzle)\n"
        f"  Round-trip writeback verified: header + bytes [0..50] bit-identical across all {hdr.record_count:,} records\n"
        f"  Total elapsed: {total_ms:.1f} ms"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sudoku-scorer", description="Sudoku Tier-Based Difficulty Scorer CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="Inspect and validate an .sdkb shard")
    p_info.add_argument("input", help="Path to .sdkb file")
    p_info.add_argument("--hist", action="store_true", help="Print full clue-count histogram")
    p_info.set_defaults(func=cmd_info)

    p_sc = sub.add_parser("selfcheck", help="Phase 0 exit check: solve N random records & verify round-trip writeback")
    p_sc.add_argument("input", help="Path to .sdkb file")
    p_sc.add_argument("--n", type=int, default=100, help="Number of random records to solve (default: 100)")
    p_sc.add_argument("--seed", type=int, default=1, help="RNG seed (default: 1)")
    p_sc.set_defaults(func=cmd_selfcheck)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

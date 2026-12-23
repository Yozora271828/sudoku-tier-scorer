"""Command-line interface for sudoku-tier-scorer (Python prototype)."""

from __future__ import annotations

import argparse
import csv
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from board import solve_unique
from defs import ScorerConfig, ScoreResult, Tech
from scorer import score_puzzle
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    Payload,
    iter_records,
    load_txt,
    read_header,
    score_copy_out,
    validate_file,
    write_payloads_inplace,
)

CSV_COLUMNS = [
    "record_idx",
    "minlex_hash",
    "clues",
    "is_minimal",
    "base_tier",
    "final_tier",
    "stalls_t2",
    "stalls_t3",
    "stalls_t4",
    "total_steps",
    "fill_steps",
    "elim_steps",
    "cands_removed",
    "technique_mask_hex",
    "elapsed_us",
]


def classify_source_mode(clues: int, is_minimal: int) -> str:
    """Classify a .sdkb record into Mode B, Mode A, Low-Clue, or Other."""
    if is_minimal == 0 and 32 <= clues <= 36:
        return "Mode B (Easy 32-36)"
    if is_minimal == 1 and clues <= 21:
        return "Low-Clue (<=21)"
    if is_minimal == 1 and 22 <= clues <= 29:
        return "Mode A (Minimal 22-29)"
    return "Other"


def _matches_mode_filter(clues: int, is_minimal: int, mode_filter: str) -> bool:
    if mode_filter == "all":
        return True
    if mode_filter == "A":
        return is_minimal == 1 and 22 <= clues <= 29
    if mode_filter == "B":
        return is_minimal == 0 and 32 <= clues <= 36
    if mode_filter == "L":
        return is_minimal == 1 and clues <= 21
    return False


def _parse_upgrade_thresh(raw: str | None) -> tuple[int, int, int, int, int, int]:
    if raw is None:
        return ScorerConfig().upgrade_thresh
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 3:
        raise ValueError(
            f"--upgrade-thresh must be 3 comma-separated positive ints (T2,T3,T4), got {raw!r}"
        )
    vals = []
    for p in parts:
        v = int(p)
        if v < 1 or v > 0xFFFF:
            raise ValueError(
                f"--upgrade-thresh values must be in 1..65535, got {v}"
            )
        vals.append(v)
    return (0, 0, vals[0], vals[1], vals[2], 0)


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

    failed = 0
    for idx in sample_indices:
        rec = records[idx]
        sol = solve_unique(rec.cells)
        if sol is None:
            print(f"FAIL: record {idx} does not have a unique solution")
            failed += 1
            continue
        for c, v in enumerate(rec.cells):
            if v != 0 and sol[c] != v:
                print(f"FAIL: record {idx} solution mismatches clue at cell {c}")
                failed += 1
                break

    print(f"Oracle solve : {n - failed}/{n} uniquely solved (seed={args.seed})")
    if failed > 0:
        return 1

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
            if (
                orig_bytes[base : base + PAYLOAD_OFFSET]
                != new_bytes[base : base + PAYLOAD_OFFSET]
            ):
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


def cmd_score(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    if args.out and args.in_place:
        print("Error: --out and --in-place are mutually exclusive.", file=sys.stderr)
        return 2

    is_sdkb = in_path.suffix.lower() == ".sdkb"
    if not is_sdkb and (args.out or args.in_place):
        print("Error: --out / --in-place are only supported for .sdkb inputs.", file=sys.stderr)
        return 2

    try:
        upgrade_thresh = _parse_upgrade_thresh(args.upgrade_thresh)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    cfg = ScorerConfig(
        allow_uniqueness=not args.no_uniqueness,
        hidden_single_first=args.hidden_single_first,
        max_aic_depth=args.max_aic_depth,
        upgrade_thresh=upgrade_thresh,
        debug_verify_with_oracle=args.verify_oracle,
        record_trace=args.trace,
    )

    # Load items as (idx, cells, minlex_hash, clues, is_minimal)
    items: list[tuple[int, tuple[int, ...], int, int, int]] = []
    if is_sdkb:
        for rec in iter_records(in_path):
            if _matches_mode_filter(rec.clues, rec.is_minimal, args.mode_filter):
                items.append(
                    (rec.index, rec.cells, rec.minlex_hash, rec.clues, rec.is_minimal)
                )
    else:
        for idx, grid in enumerate(load_txt(in_path)):
            clues = sum(1 for v in grid if v != 0)
            items.append((idx, tuple(grid), 0, clues, 0))

    if args.sample is not None and args.sample < len(items):
        rng = random.Random(args.seed)
        chosen = set(rng.sample(range(len(items)), args.sample))
        items = [it for pos, it in enumerate(items) if pos in chosen]

    base_hist: Counter[int] = Counter()
    final_hist: Counter[int] = Counter()
    mode_final_hist: dict[str, Counter[int]] = {}
    tech_hits: Counter[Tech] = Counter()
    updates: dict[int, Payload] = {}
    csv_rows: list[list[object]] = []
    invalid_count = 0
    total_us = 0

    for idx, cells, minlex_hash, clues, is_minimal in items:
        t0 = time.perf_counter_ns()
        res: ScoreResult = score_puzzle(cells, config=cfg)
        elapsed_us = (time.perf_counter_ns() - t0) // 1000
        total_us += elapsed_us

        if res.invalid:
            invalid_count += 1
        base_hist[res.base_tier] += 1
        final_hist[res.final_tier] += 1
        for tech in Tech:
            if res.technique_mask & (1 << int(tech)):
                tech_hits[tech] += 1
        mode_label = classify_source_mode(clues, is_minimal) if is_sdkb else "txt"
        mode_final_hist.setdefault(mode_label, Counter())[res.final_tier] += 1
        updates[idx] = res.payload()

        csv_rows.append(
            [
                idx,
                f"{minlex_hash:016x}",
                clues,
                is_minimal,
                res.base_tier,
                res.final_tier,
                res.stalls[2],
                res.stalls[3],
                res.stalls[4],
                res.total_steps,
                res.fill_steps,
                res.elim_steps,
                res.cands_removed,
                f"{res.technique_mask:08x}",
                elapsed_us,
            ]
        )

        if args.trace and res.trace is not None:
            print(
                f"=== Record #{idx} (clues={clues}, base=T{res.base_tier}, "
                f"final=T{res.final_tier}, stalls={res.stalls[2:5]}, "
                f"mask=0x{res.technique_mask:08x}) ==="
            )
            for step_no, st in enumerate(res.trace, start=1):
                if st.tier > 1 or args.trace_all:
                    print(f"  [{step_no:02d}] T{st.tier} {st.tech.name}: {st.detail}")

    if args.csv_out:
        csv_path = Path(args.csv_out)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_COLUMNS)
            writer.writerows(csv_rows)

    if is_sdkb and args.out:
        score_copy_out(
            in_path,
            args.out,
            lambda r: updates.get(r.index, r.payload),
        )
    elif is_sdkb and args.in_place:
        write_payloads_inplace(in_path, updates)

    n = len(items)
    mean_us = (total_us / n) if n else 0.0
    print(f"Scored       : {n:,} puzzles from {in_path}")
    print(f"Oracle mode  : {'ON (0 failures)' if args.verify_oracle else 'OFF'}")
    print(f"Invalid      : {invalid_count:,}")
    print(f"Mean time    : {mean_us:,.1f} us/puzzle")
    print("Base tier    :", dict(sorted(base_hist.items())))
    print("Final tier   :", dict(sorted(final_hist.items())))
    print("By source mode (final_tier):")
    for mode_label, hist in sorted(mode_final_hist.items()):
        total_m = sum(hist.values())
        le2 = hist[1] + hist[2]
        pct_le2 = (100.0 * le2 / total_m) if total_m else 0.0
        print(
            f"  {mode_label:<24}: n={total_m:,}, T<=2={le2:,} ({pct_le2:.1f}%), "
            f"dist={dict(sorted(hist.items()))}"
        )

    if args.tech_stats:
        print("Technique hits (puzzles triggering bit):")
        for tech in sorted(Tech, key=int):
            cnt = tech_hits[tech]
            t_bit = int(tech)
            if cnt > 0 or (9 <= t_bit <= 19) or (22 <= t_bit <= 25) or t_bit == 31:
                print(f"  bit {t_bit:2d} {tech.name:<22}: {cnt:,}")

    if args.csv_out:
        print(f"CSV written  : {args.csv_out}")
    if args.out:
        print(f"SDKB written : {args.out}")
    elif args.in_place:
        print(f"SDKB updated : {in_path} (in-place)")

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

    p_score = sub.add_parser("score", help="Score a .sdkb shard or 81-char .txt file")
    p_score.add_argument("input", help="Input .sdkb or .txt path")
    p_score.add_argument("--out", help="Output .sdkb path (atomic copy-out)")
    p_score.add_argument(
        "--in-place", action="store_true", help="Update .sdkb payload bytes in-place"
    )
    p_score.add_argument("--csv-out", help="Optional companion analytics CSV output path")
    p_score.add_argument(
        "--verify-oracle",
        action="store_true",
        help="Enable unique-solution oracle assertion on every step",
    )
    p_score.add_argument("--sample", type=int, default=None, help="Randomly sample N puzzles")
    p_score.add_argument("--seed", type=int, default=1, help="Sampling seed")
    p_score.add_argument(
        "--mode-filter",
        choices=("all", "A", "B", "L"),
        default="all",
        help="Filter .sdkb records by source mode (A=22-29 min, B=32-36 easy, L=<=21 min)",
    )
    p_score.add_argument(
        "--upgrade-thresh",
        default=None,
        help="Override stall upgrade thresholds as T2,T3,T4 (e.g. 8,5,10)",
    )
    p_score.add_argument(
        "--hidden-single-first",
        action="store_true",
        help="Scan Hidden Single before Naked Single in Tier 1",
    )
    p_score.add_argument(
        "--no-uniqueness",
        action="store_true",
        help="Disable Unique Rectangle detectors (sets allow_uniqueness=False)",
    )
    p_score.add_argument(
        "--max-aic-depth",
        type=int,
        default=12,
        help="Maximum odd link depth for Tier 4 X-Chain / XY-Chain / AIC BFS (default: 12)",
    )
    p_score.add_argument(
        "--tech-stats",
        action="store_true",
        help="Print per-technique bit hit counts across scored puzzles",
    )
    p_score.add_argument(
        "--trace",
        action="store_true",
        help="Print Tier 2+ solving steps for each scored puzzle",
    )
    p_score.add_argument(
        "--trace-all",
        action="store_true",
        help="When combined with --trace, also print Tier 1 placements",
    )
    p_score.set_defaults(func=cmd_score)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

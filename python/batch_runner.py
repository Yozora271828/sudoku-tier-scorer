"""Phase 7 sharded batch scoring orchestrator, byte-exact auditor & analytics aggregator.

Subcommands:
  score     : Stage .sdkb shard(s) to fast local storage, score with C++20 sudoku-scorer,
              audit byte-exact integrity, and commit atomically (.csv first, .sdkb marker last)
              with idempotent resume and checkpoint.jsonl logging.
  verify    : Independently audit scored .sdkb shard(s) against original inputs (header[0..31],
              record[0..50], payload[51..59] vs CSV) and optionally invoke downstream
              sudoku-generator (sudoku_factory) stats & verify.
  summarize : Aggregate per-shard CSVs (or .sdkb payloads) into bank_summary.json and
              bank_summary.md with optional offline --preview-thresh re-bucketing.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from defs import Tech
from scorer import apply_upgrade
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_FMT,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    iter_records,
    read_header,
    validate_file,
)

EXPECTED_CSV_HEADER: list[str] = [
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

# Reference baseline from Phase 4 105k generated-bank weighted projection (Design.md §3.2)
PHASE4_105K_REF_PCT: dict[int, float] = {
    1: 49.5,
    2: 22.2,
    3: 17.7,
    4: 8.8,
    5: 1.9,
}


class VerificationError(RuntimeError):
    """Raised when a scored .sdkb shard or companion CSV fails integrity auditing."""


@dataclass(frozen=True)
class ShardAudit:
    shard_name: str
    record_count: int
    dedup_mode: int
    flags: int
    input_sha256: str
    output_sha256: str
    base_tier_hist: dict[int, int]
    final_tier_hist: dict[int, int]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _classify_source_mode(clues: int, is_minimal: int) -> str:
    if is_minimal == 0 and 32 <= clues <= 36:
        return "Mode B (Easy 32-36)"
    if is_minimal == 1 and clues <= 21:
        return "Low-Clue (<=21)"
    if is_minimal == 1 and 22 <= clues <= 29:
        return "Mode A (Minimal 22-29)"
    return "Other"


def _parse_thresh_triple(raw: str) -> tuple[int, int, int, int, int, int]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 3:
        raise ValueError(f"Expected 3 comma-separated integers (T2,T3,T4), got {raw!r}")
    vals = [int(p) for p in parts]
    if any(v < 1 or v > 65535 for v in vals):
        raise ValueError(f"Thresholds must be in 1..65535, got {raw!r}")
    return (0, 0, vals[0], vals[1], vals[2], 0)


def discover_sdkb_inputs(input_path: Path, glob_pattern: str = "*.sdkb") -> list[Path]:
    """Return sorted list of input .sdkb shard paths from a single file or directory."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    if input_path.is_file():
        if input_path.suffix.lower() != ".sdkb":
            raise ValueError(f"Input file must have .sdkb extension: {input_path}")
        return [input_path]
    shards = sorted(p for p in input_path.glob(glob_pattern) if p.is_file())
    if not shards:
        raise FileNotFoundError(
            f"No .sdkb shards matching {glob_pattern!r} found in {input_path}"
        )
    return shards


def resolve_generator_bin(path_or_dir: Path) -> Path:
    """Resolve sudoku_factory executable from a direct file path or generator repo directory."""
    if not path_or_dir.exists():
        raise FileNotFoundError(f"Generator path does not exist: {path_or_dir}")
    if path_or_dir.is_file():
        return path_or_dir

    candidates = [
        path_or_dir / "build" / "msvc-release" / "sudoku_factory.exe",
        path_or_dir / "build" / "Release" / "sudoku_factory.exe",
        path_or_dir / "build" / "sudoku_factory.exe",
        path_or_dir / "build" / "sudoku_factory",
        path_or_dir / "build" / "msvc-debug" / "sudoku_factory.exe",
        path_or_dir / "sudoku_factory.exe",
        path_or_dir / "sudoku_factory",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(
        f"Could not locate sudoku_factory executable under {path_or_dir}"
    )


def _atomic_copy_file(src: Path, dst: Path) -> None:
    """Copy src to dst atomically via same-directory temp file + fsync + os.replace."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.{os.getpid()}.tmp"
    try:
        with src.open("rb") as fin, tmp.open("wb") as fout:
            shutil.copyfileobj(fin, fout, length=1024 * 1024)
            fout.flush()
            os.fsync(fout.fileno())
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _atomic_write_text(dst: Path, content: str) -> None:
    """Write UTF-8 LF text atomically via same-directory temp file + fsync + os.replace."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.{os.getpid()}.tmp"
    try:
        with tmp.open("wb") as fout:
            fout.write(content.encode("utf-8"))
            fout.flush()
            os.fsync(fout.fileno())
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _append_jsonl(dst: Path, record: dict) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
    with dst.open("ab") as fout:
        fout.write(line)
        fout.flush()
        os.fsync(fout.fileno())


def _cleanup_shard_temps(output_dir: Path, shard_name: str, csv_name: str) -> None:
    """Remove any leftover temporary staging files for this shard in output_dir."""
    if not output_dir.exists():
        return
    for pattern in (f".{shard_name}.*.tmp", f".{csv_name}.*.tmp"):
        for tmp in output_dir.glob(pattern):
            try:
                tmp.unlink()
            except OSError:
                pass


def verify_scored_shard(
    in_sdkb: Path,
    out_sdkb: Path,
    out_csv: Path | None = None,
    *,
    allow_unscored: bool = False,
) -> ShardAudit:
    """Audit scored .sdkb (and optional companion CSV) for byte-exact non-destructive integrity."""
    if not out_sdkb.is_file():
        raise VerificationError(f"Missing scored .sdkb: {out_sdkb}")

    out_errors = validate_file(out_sdkb)
    if out_errors:
        raise VerificationError(
            f"Scored .sdkb failed structural validation ({len(out_errors)} errors): {out_errors[0]}"
        )

    in_hdr = read_header(in_sdkb)
    out_hdr = read_header(out_sdkb)
    if in_hdr.record_count != out_hdr.record_count:
        raise VerificationError(
            f"Record count mismatch: input={in_hdr.record_count}, output={out_hdr.record_count}"
        )

    in_bytes = in_sdkb.read_bytes()
    out_bytes = out_sdkb.read_bytes()
    expected_size = HEADER_SIZE + in_hdr.record_count * RECORD_SIZE
    if len(in_bytes) != expected_size or len(out_bytes) != expected_size:
        raise VerificationError(
            f"Unexpected file size: input={len(in_bytes)}, output={len(out_bytes)}, expected={expected_size}"
        )
    if in_bytes[:HEADER_SIZE] != out_bytes[:HEADER_SIZE]:
        raise VerificationError("32-byte SDKB header was modified by scorer")

    base_hist: Counter[int] = Counter()
    final_hist: Counter[int] = Counter()
    payloads: list[tuple[int, int, int, int]] = []

    for i in range(in_hdr.record_count):
        off = HEADER_SIZE + i * RECORD_SIZE
        if in_bytes[off : off + PAYLOAD_OFFSET] != out_bytes[off : off + PAYLOAD_OFFSET]:
            raise VerificationError(
                f"Generator-owned bytes [0..50] modified at record #{i}"
            )
        ft, bt, st, mask = struct.unpack_from(PAYLOAD_FMT, out_bytes, off + PAYLOAD_OFFSET)
        if not allow_unscored and (ft < 1 or ft > 5 or bt < 1 or bt > 5):
            raise VerificationError(
                f"Invalid/unscored tier payload at record #{i}: final_tier={ft}, base_tier={bt}"
            )
        base_hist[bt] += 1
        final_hist[ft] += 1
        payloads.append((ft, bt, st, mask))

    if out_csv is not None:
        if not out_csv.is_file():
            raise VerificationError(f"Missing companion CSV: {out_csv}")
        with out_csv.open("r", encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header != EXPECTED_CSV_HEADER:
                raise VerificationError(
                    f"Unexpected CSV header in {out_csv.name}: {header}"
                )
            row_count = 0
            for idx, row in enumerate(reader):
                if len(row) != len(EXPECTED_CSV_HEADER):
                    raise VerificationError(
                        f"Malformed CSV row #{idx} in {out_csv.name}: {len(row)} columns"
                    )
                if idx >= in_hdr.record_count:
                    raise VerificationError(
                        f"CSV {out_csv.name} has more rows than .sdkb ({in_hdr.record_count})"
                    )
                rec_idx = int(row[0])
                bt_csv = int(row[4])
                ft_csv = int(row[5])
                st2 = int(row[6])
                st3 = int(row[7])
                st4 = int(row[8])
                mask_csv = int(row[13], 16)
                exp_st = {0: 0, 1: 0, 2: st2, 3: st3, 4: st4, 5: 1}.get(bt_csv, -1)

                ft_bin, bt_bin, st_bin, mask_bin = payloads[idx]
                if (
                    rec_idx != idx
                    or ft_csv != ft_bin
                    or bt_csv != bt_bin
                    or exp_st != st_bin
                    or mask_csv != mask_bin
                ):
                    raise VerificationError(
                        f"CSV vs .sdkb payload mismatch at record #{idx} in {out_csv.name}"
                    )
                row_count += 1

            if row_count != in_hdr.record_count:
                raise VerificationError(
                    f"CSV row count mismatch in {out_csv.name}: got {row_count}, expected {in_hdr.record_count}"
                )

    return ShardAudit(
        shard_name=in_sdkb.name,
        record_count=in_hdr.record_count,
        dedup_mode=in_hdr.dedup_mode,
        flags=in_hdr.flags,
        input_sha256=_sha256_bytes(in_bytes),
        output_sha256=_sha256_bytes(out_bytes),
        base_tier_hist=dict(sorted(base_hist.items())),
        final_tier_hist=dict(sorted(final_hist.items())),
    )


def cmd_score(args: argparse.Namespace) -> int:
    scorer_bin = Path(args.scorer)
    if not scorer_bin.is_file():
        raise FileNotFoundError(f"Scorer binary not found: {scorer_bin}")

    input_path = Path(args.input)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    shards = discover_sdkb_inputs(input_path, args.glob)

    # Pre-validate inputs, check overwrite guard & homogeneous dedup_mode
    dedup_modes: dict[int, list[str]] = {}
    for shard in shards:
        out_sdkb = output_dir / shard.name
        if shard.resolve() == out_sdkb.resolve():
            raise ValueError(
                f"Refusing to overwrite input shard in-place: {shard.resolve()} == {out_sdkb.resolve()}"
            )
        errs = validate_file(shard)
        if errs:
            raise VerificationError(
                f"Input shard {shard} failed validation ({len(errs)} errors): {errs[0]}"
            )
        hdr = read_header(shard)
        dedup_modes.setdefault(hdr.dedup_mode, []).append(shard.name)

    if len(dedup_modes) > 1 and not args.allow_mixed_dedup_mode:
        summary = ", ".join(
            f"dedup_mode={m} ({len(names)} files)" for m, names in sorted(dedup_modes.items())
        )
        raise ValueError(
            f"Mixed dedup_mode detected across input shards ({summary}). "
            "Pass --allow-mixed-dedup-mode to override."
        )

    checkpoint_path = output_dir / "checkpoint.jsonl"
    work_dir_arg = Path(args.work_dir) if args.work_dir else None
    temp_ctx = None
    if work_dir_arg is not None:
        work_dir_arg.mkdir(parents=True, exist_ok=True)
        work_dir = work_dir_arg
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="sdkb_batch_work_")
        work_dir = Path(temp_ctx.name)

    scored_count = 0
    skipped_count = 0
    total_records = 0
    batch_t0 = time.perf_counter()

    try:
        for idx, shard in enumerate(shards, start=1):
            out_sdkb = output_dir / shard.name
            out_csv = output_dir / f"{shard.stem}.csv"
            _cleanup_shard_temps(output_dir, out_sdkb.name, out_csv.name)

            # Idempotent resume check: skip ONLY if BOTH .sdkb and .csv exist and verify cleanly
            if not args.force and out_sdkb.is_file() and out_csv.is_file():
                try:
                    audit = verify_scored_shard(shard, out_sdkb, out_csv)
                    skipped_count += 1
                    total_records += audit.record_count
                    print(
                        f"[{idx}/{len(shards)}] SKIP {shard.name} "
                        f"({audit.record_count:,} records, verified OK)"
                    )
                    _append_jsonl(
                        checkpoint_path,
                        {
                            "timestamp_utc": _utc_now_iso(),
                            "shard": shard.name,
                            "status": "skipped",
                            "dedup_mode": audit.dedup_mode,
                            "flags": audit.flags,
                            "record_count": audit.record_count,
                            "input_sha256": audit.input_sha256,
                            "output_sha256": audit.output_sha256,
                            "oracle_verified": bool(args.verify_oracle),
                            "base_tier_hist": audit.base_tier_hist,
                            "final_tier_hist": audit.final_tier_hist,
                        },
                    )
                    continue
                except VerificationError as exc:
                    print(
                        f"[{idx}/{len(shards)}] WARN existing output for {shard.name} "
                        f"failed audit ({exc}); cleaning up and re-scoring..."
                    )
                    for stale in (out_sdkb, out_csv):
                        if stale.exists():
                            stale.unlink()
            elif not args.force and (out_sdkb.is_file() or out_csv.is_file()):
                print(
                    f"[{idx}/{len(shards)}] WARN partial output found for {shard.name}; "
                    "cleaning up and re-scoring..."
                )
                for stale in (out_sdkb, out_csv):
                    if stale.exists():
                        stale.unlink()

            # Stage input on fast local storage, score, verify locally, then commit atomically
            work_in = work_dir / f"{shard.stem}.in.sdkb"
            work_out_sdkb = work_dir / f"{shard.stem}.out.sdkb"
            work_out_csv = work_dir / f"{shard.stem}.out.csv"

            try:
                shutil.copy2(shard, work_in)

                cmd = [
                    str(scorer_bin),
                    "score",
                    str(work_in),
                    "--out",
                    str(work_out_sdkb),
                    "--csv-out",
                    str(work_out_csv),
                    "--threads",
                    str(args.threads),
                    "--upgrade-thresh",
                    str(args.upgrade_thresh),
                    "--max-aic-depth",
                    str(args.max_aic_depth),
                    "--tech-stats",
                ]
                if args.verify_oracle:
                    cmd.append("--verify-oracle")
                if args.no_uniqueness:
                    cmd.append("--no-uniqueness")
                if args.hidden_single_first:
                    cmd.append("--hidden-single-first")

                print(
                    f"[{idx}/{len(shards)}] SCORE {shard.name} "
                    f"(oracle={'ON' if args.verify_oracle else 'OFF'}, threads={args.threads})..."
                )
                t0 = time.perf_counter()
                proc = subprocess.run(cmd, capture_output=True, text=True)
                wall_sec = time.perf_counter() - t0
                if proc.returncode != 0:
                    sys.stderr.write(proc.stdout)
                    sys.stderr.write(proc.stderr)
                    raise RuntimeError(
                        f"sudoku-scorer failed on {shard.name} with exit code {proc.returncode}"
                    )

                # Local byte-exact integrity check BEFORE writing to destination
                audit = verify_scored_shard(work_in, work_out_sdkb, work_out_csv)

                # Atomic commit order: write .csv FIRST, then .sdkb LAST as commit marker
                _atomic_copy_file(work_out_csv, out_csv)
                _atomic_copy_file(work_out_sdkb, out_sdkb)

                pps = (audit.record_count / wall_sec) if wall_sec > 0 else 0.0
                scored_count += 1
                total_records += audit.record_count
                print(
                    f"[{idx}/{len(shards)}] DONE  {shard.name}: {audit.record_count:,} records "
                    f"in {wall_sec:.2f}s ({pps:,.0f} puzzles/s) | "
                    f"final_tier={audit.final_tier_hist}"
                )

                _append_jsonl(
                    checkpoint_path,
                    {
                        "timestamp_utc": _utc_now_iso(),
                        "shard": shard.name,
                        "status": "scored",
                        "dedup_mode": audit.dedup_mode,
                        "flags": audit.flags,
                        "record_count": audit.record_count,
                        "input_sha256": audit.input_sha256,
                        "output_sha256": audit.output_sha256,
                        "oracle_verified": bool(args.verify_oracle),
                        "threads": args.threads,
                        "wall_sec": round(wall_sec, 4),
                        "puzzles_per_sec": round(pps, 1),
                        "base_tier_hist": audit.base_tier_hist,
                        "final_tier_hist": audit.final_tier_hist,
                    },
                )
            finally:
                for tmp_f in (work_in, work_out_sdkb, work_out_csv):
                    if tmp_f.exists():
                        try:
                            tmp_f.unlink()
                        except OSError:
                            pass
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    total_wall = time.perf_counter() - batch_t0
    print(
        f"\nBatch complete: scored={scored_count}, skipped={skipped_count}, "
        f"total_records={total_records:,}, wall={total_wall:.2f}s"
    )
    print(f"Checkpoint log: {checkpoint_path}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    output_dir = Path(args.output_dir)
    shards = discover_sdkb_inputs(input_path, args.glob)

    gen_bin: Path | None = None
    if args.generator_bin:
        gen_bin = resolve_generator_bin(Path(args.generator_bin))
        print(f"Downstream verifier: {gen_bin}")

    total_records = 0
    for idx, shard in enumerate(shards, start=1):
        out_sdkb = output_dir / shard.name
        out_csv = None if args.skip_csv else (output_dir / f"{shard.stem}.csv")
        audit = verify_scored_shard(shard, out_sdkb, out_csv)
        total_records += audit.record_count
        print(
            f"[{idx}/{len(shards)}] BYTE-AUDIT OK: {shard.name} "
            f"({audit.record_count:,} records, dedup={audit.dedup_mode}, "
            f"flags=0x{audit.flags:02x}, final_tier={audit.final_tier_hist})"
        )

        if gen_bin is not None:
            stats_proc = subprocess.run(
                [str(gen_bin), "stats", str(out_sdkb)],
                capture_output=True,
                text=True,
            )
            if stats_proc.returncode != 0:
                sys.stderr.write(stats_proc.stdout)
                sys.stderr.write(stats_proc.stderr)
                raise VerificationError(
                    f"sudoku_factory stats failed on {out_sdkb} (exit {stats_proc.returncode})"
                )

            # Deep canonical Minlex verification applies only when kFlagCanonicalStored (0x01) is set
            canonical_stored = (audit.flags & 0x01) != 0
            eff_sample = args.factory_sample if canonical_stored else 0
            if not canonical_stored and args.factory_sample > 0:
                print(
                    f"  note: {shard.name} has flags=0x{audit.flags:02x} (non-canonical); "
                    "running sudoku_factory verify --sample 0 (structural + dedup hash audit)"
                )
            verify_proc = subprocess.run(
                [str(gen_bin), "verify", "--sample", str(eff_sample), str(out_sdkb)],
                capture_output=True,
                text=True,
            )
            if verify_proc.returncode != 0:
                sys.stderr.write(verify_proc.stdout)
                sys.stderr.write(verify_proc.stderr)
                raise VerificationError(
                    f"sudoku_factory verify failed on {out_sdkb} (exit {verify_proc.returncode})"
                )
            print(
                f"  DOWNSTREAM OK: sudoku_factory stats + verify --sample {eff_sample} PASSED"
            )

    print(
        f"\nVerification PASSED: {len(shards)} shard(s), {total_records:,} records audited cleanly."
    )
    return 0


def cmd_summarize(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    if not output_dir.is_dir():
        raise FileNotFoundError(f"Output directory not found: {output_dir}")

    preview_thresh = _parse_thresh_triple(args.preview_thresh) if args.preview_thresh else None

    csv_files = sorted(
        p for p in output_dir.glob("*.csv") if p.is_file() and p.name != "bank_summary.csv"
    )
    sdkb_files = sorted(p for p in output_dir.glob("*.sdkb") if p.is_file())

    if not csv_files and not sdkb_files:
        raise FileNotFoundError(f"No .csv or .sdkb files found in {output_dir}")

    total_records = 0
    base_hist: Counter[int] = Counter()
    final_hist: Counter[int] = Counter()
    preview_hist: Counter[int] = Counter()
    mode_totals: Counter[str] = Counter()
    mode_final: dict[str, Counter[int]] = {}
    tech_hits: Counter[int] = Counter()
    total_cpu_us = 0
    per_shard: list[dict] = []

    if csv_files:
        source_kind = "csv"
        for csv_path in csv_files:
            s_records = 0
            s_base: Counter[int] = Counter()
            s_final: Counter[int] = Counter()
            s_cpu_us = 0
            with csv_path.open("r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    clues = int(row["clues"])
                    is_min = int(row["is_minimal"])
                    bt = int(row["base_tier"])
                    ft = int(row["final_tier"])
                    st2 = int(row["stalls_t2"])
                    st3 = int(row["stalls_t3"])
                    st4 = int(row["stalls_t4"])
                    mask = int(row["technique_mask_hex"], 16)
                    el_us = int(row["elapsed_us"])

                    s_records += 1
                    total_records += 1
                    s_base[bt] += 1
                    s_final[ft] += 1
                    base_hist[bt] += 1
                    final_hist[ft] += 1
                    s_cpu_us += el_us
                    total_cpu_us += el_us

                    if preview_thresh is not None:
                        p_ft = apply_upgrade(bt, [0, 0, st2, st3, st4, 1 if bt == 5 else 0], preview_thresh)
                        preview_hist[p_ft] += 1

                    mode = _classify_source_mode(clues, is_min)
                    mode_totals[mode] += 1
                    mode_final.setdefault(mode, Counter())[ft] += 1

                    for t in Tech:
                        if mask & (1 << int(t)):
                            tech_hits[int(t)] += 1

            per_shard.append(
                {
                    "shard": csv_path.stem + ".sdkb",
                    "records": s_records,
                    "mean_cpu_us": round(s_cpu_us / s_records, 1) if s_records else 0.0,
                    "base_tier_hist": dict(sorted(s_base.items())),
                    "final_tier_hist": dict(sorted(s_final.items())),
                }
            )
    else:
        source_kind = "sdkb"
        for sdkb_path in sdkb_files:
            s_records = 0
            s_base = Counter()
            s_final = Counter()
            for rec in iter_records(sdkb_path):
                ft, bt, st, mask = rec.payload
                s_records += 1
                total_records += 1
                s_base[bt] += 1
                s_final[ft] += 1
                base_hist[bt] += 1
                final_hist[ft] += 1

                if preview_thresh is not None:
                    stalls = [0, 0, 0, 0, 0, 0]
                    if 2 <= bt <= 5:
                        stalls[bt] = st
                    preview_hist[apply_upgrade(bt, stalls, preview_thresh)] += 1

                mode = _classify_source_mode(rec.clues, rec.is_minimal)
                mode_totals[mode] += 1
                mode_final.setdefault(mode, Counter())[ft] += 1

                for t in Tech:
                    if mask & (1 << int(t)):
                        tech_hits[int(t)] += 1

            per_shard.append(
                {
                    "shard": sdkb_path.name,
                    "records": s_records,
                    "mean_cpu_us": None,
                    "base_tier_hist": dict(sorted(s_base.items())),
                    "final_tier_hist": dict(sorted(s_final.items())),
                }
            )

    summary = {
        "generated_utc": _utc_now_iso(),
        "output_dir": str(output_dir),
        "source_kind": source_kind,
        "shard_count": len(per_shard),
        "total_records": total_records,
        "mean_cpu_us": round(total_cpu_us / total_records, 1)
        if (source_kind == "csv" and total_records)
        else None,
        "base_tier_hist": {str(k): base_hist.get(k, 0) for k in range(1, 6)},
        "final_tier_hist": {str(k): final_hist.get(k, 0) for k in range(1, 6)},
        "preview_thresh": args.preview_thresh,
        "preview_final_tier_hist": (
            {str(k): preview_hist.get(k, 0) for k in range(1, 6)}
            if preview_thresh is not None
            else None
        ),
        "source_mode_breakdown": {
            m: {
                "count": mode_totals[m],
                "final_tier_hist": {str(k): mode_final[m].get(k, 0) for k in range(1, 6)},
            }
            for m in sorted(mode_totals)
        },
        "tech_hits": {
            f"{int(t)}:{t.name}": tech_hits.get(int(t), 0) for t in Tech
        },
        "per_shard": per_shard,
    }

    # Render Markdown report
    md_lines: list[str] = [
        "# Batch Scoring Summary Report",
        "",
        f"- **Generated (UTC):** `{summary['generated_utc']}`",
        f"- **Shards:** `{summary['shard_count']}` (`{total_records:,}` puzzles total)",
    ]
    if summary["mean_cpu_us"] is not None:
        md_lines.append(f"- **Mean CPU Time:** `{summary['mean_cpu_us']:.1f} us/puzzle`")
    md_lines.extend(
        [
            "",
            "## 5-Tier Difficulty Distribution",
            "",
            "| Tier | `base_tier` Count (%) | `final_tier` Count (%) | Ref: Phase 4 105k Generated Bank |",
            "| :---: | ---: | ---: | ---: |",
        ]
    )
    for t in range(1, 6):
        bc = base_hist.get(t, 0)
        fc = final_hist.get(t, 0)
        bp = (100.0 * bc / total_records) if total_records else 0.0
        fp = (100.0 * fc / total_records) if total_records else 0.0
        md_lines.append(
            f"| **Tier {t}** | {bc:,} ({bp:.2f}%) | {fc:,} ({fp:.2f}%) | {PHASE4_105K_REF_PCT[t]:.1f}% |"
        )
    md_lines.extend(
        [
            "",
            "> **Note:** *Ref: Phase 4 105k Generated Bank* shows the weighted projection for the generated `dedup_mode = 0` bank (`Low-Clue / Mode A / Mode B`) as a reference baseline only; external corpora (e.g., `40k_test.sdkb`) naturally have independent difficulty distributions.",
        ]
    )

    if preview_thresh is not None:
        md_lines.extend(
            [
                "",
                f"## Offline Threshold Preview (`--preview-thresh {args.preview_thresh}`)",
                "",
                "| Tier | Preview `final_tier` Count (%) |",
                "| :---: | ---: |",
            ]
        )
        for t in range(1, 6):
            pc = preview_hist.get(t, 0)
            pp = (100.0 * pc / total_records) if total_records else 0.0
            md_lines.append(f"| **Tier {t}** | {pc:,} ({pp:.2f}%) |")

    md_lines.extend(
        [
            "",
            "## Source Mode Breakdown (`final_tier`)",
            "",
            "| Source Mode | Total | T1 | T2 | T3 | T4 | T5 |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for m in sorted(mode_totals):
        c_map = mode_final[m]
        md_lines.append(
            f"| {m} | {mode_totals[m]:,} | {c_map.get(1, 0):,} | {c_map.get(2, 0):,} | "
            f"{c_map.get(3, 0):,} | {c_map.get(4, 0):,} | {c_map.get(5, 0):,} |"
        )

    md_lines.extend(
        [
            "",
            "## Technique Bit Coverage",
            "",
            "| Bit | Technique | Puzzles Hit | Hit Rate |",
            "| :---: | :--- | ---: | ---: |",
        ]
    )
    for t in Tech:
        cnt = tech_hits.get(int(t), 0)
        pct = (100.0 * cnt / total_records) if total_records else 0.0
        md_lines.append(f"| `{int(t)}` | `{t.name}` | {cnt:,} | {pct:.2f}% |")

    md_lines.append("")
    md_text = "\n".join(md_lines)

    json_out = Path(args.report_out) if args.report_out else (output_dir / "bank_summary.json")
    md_out = Path(args.md_out) if args.md_out else json_out.with_suffix(".md")
    _atomic_write_text(json_out, json.dumps(summary, indent=2) + "\n")
    _atomic_write_text(md_out, md_text)

    print(md_text)
    print(f"Summary JSON: {json_out}")
    print(f"Summary MD  : {md_out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="batch_runner.py",
        description="Sharded C++20 Sudoku batch scoring, verification, and analytics runner",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_score = sub.add_parser(
        "score",
        help="Score a single .sdkb file or directory of .sdkb shards with atomic checkpointing",
    )
    p_score.add_argument("--scorer", required=True, help="Path to C++20 sudoku-scorer binary")
    p_score.add_argument("--input", required=True, help="Input .sdkb file or directory of shards")
    p_score.add_argument("--output-dir", required=True, help="Output directory for scored shards")
    p_score.add_argument("--work-dir", default=None, help="Optional fast local scratch directory")
    p_score.add_argument("--glob", default="*.sdkb", help="Shard glob pattern (default: *.sdkb)")
    p_score.add_argument("--threads", type=int, default=0, help="Worker threads (0 = auto)")
    p_score.add_argument(
        "--verify-oracle",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Assert unique-solution oracle on every step (default: ON)",
    )
    p_score.add_argument(
        "--upgrade-thresh",
        default="8,5,9",
        help="Stall upgrade thresholds T2,T3,T4 (default: 8,5,9)",
    )
    p_score.add_argument(
        "--max-aic-depth",
        type=int,
        default=12,
        help="Max Tier 4 chain link depth (default: 12)",
    )
    p_score.add_argument("--no-uniqueness", action="store_true", help="Disable UR/UL detectors")
    p_score.add_argument(
        "--hidden-single-first",
        action="store_true",
        help="Scan Hidden Single before Naked Single",
    )
    p_score.add_argument(
        "--allow-mixed-dedup-mode",
        action="store_true",
        help="Allow mixed dedup_mode shards in one batch",
    )
    p_score.add_argument(
        "--force",
        action="store_true",
        help="Re-score shards even when valid scored outputs already exist",
    )
    p_score.set_defaults(func=cmd_score)

    p_ver = sub.add_parser(
        "verify",
        help="Audit scored .sdkb shards against original inputs (and optional sudoku_factory)",
    )
    p_ver.add_argument("--input", required=True, help="Original unscored .sdkb file or directory")
    p_ver.add_argument("--output-dir", required=True, help="Directory holding scored outputs")
    p_ver.add_argument("--glob", default="*.sdkb", help="Shard glob pattern (default: *.sdkb)")
    p_ver.add_argument("--skip-csv", action="store_true", help="Skip companion CSV cross-check")
    p_ver.add_argument(
        "--generator-bin",
        default=None,
        help="Path to sudoku_factory binary or sudoku-generator repo directory",
    )
    p_ver.add_argument(
        "--factory-sample",
        type=int,
        default=2000,
        help="Sample size for sudoku_factory verify on canonical shards (default: 2000)",
    )
    p_ver.set_defaults(func=cmd_verify)

    p_sum = sub.add_parser(
        "summarize",
        help="Aggregate scored CSVs (or .sdkb files) into bank_summary.json and bank_summary.md",
    )
    p_sum.add_argument("--output-dir", required=True, help="Directory holding scored outputs")
    p_sum.add_argument("--report-out", default=None, help="Output JSON path (default: bank_summary.json)")
    p_sum.add_argument("--md-out", default=None, help="Output Markdown path (default: bank_summary.md)")
    p_sum.add_argument(
        "--preview-thresh",
        default=None,
        help="Optional T2,T3,T4 thresholds for offline re-bucketing preview",
    )
    p_sum.set_defaults(func=cmd_summarize)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

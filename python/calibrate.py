"""Phase 4 calibration, offline threshold-sweep analysis, and golden dataset freeze.

Subcommands:
  sample-run    : P4.1 stratified 5,000-puzzle oracle-verified run (dedup_mode=0 only)
  analyze       : P4.2 offline histograms, percentiles, threshold sweep & 105k projection
  freeze-golden : P4.3 deterministic golden_2000.sdkb + expected CSV + meta.json freeze
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import sys
import time
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from cli import CSV_COLUMNS
from defs import ScorerConfig, Tech
from scorer import apply_upgrade, score_puzzle
from sdkb_io import PuzzleRecord, iter_records, read_header, validate_file, write_sdkb

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"

# Exact source-mode counts across dedup_mode=0 shards phase2_bank_000..002.sdkb (105,000 total)
BANK_105K_COUNTS: dict[str, int] = {
    "Low-Clue": 46301,
    "Mode A": 46957,
    "Mode B": 11742,
}

REACHABLE_MVP_BITS: tuple[int, ...] = tuple(
    list(range(0, 11)) + list(range(12, 21)) + list(range(22, 27)) + [31]
)
OPTIONAL_RARE_PIN_BITS: tuple[int, ...] = (11, 21, 27)

CALIBRATION_CSV_COLUMNS: list[str] = [*CSV_COLUMNS, "source_shard", "source_mode"]
GOLDEN_CSV_COLUMNS: list[str] = [c for c in CSV_COLUMNS if c != "elapsed_us"]

DEFAULT_CANDIDATE_THRESHOLDS: tuple[tuple[int, int, int], ...] = (
    (8, 5, 3),
    (8, 5, 6),
    (8, 5, 7),
    (8, 5, 8),
    (8, 5, 9),
    (8, 5, 10),
    (8, 5, 12),
    (8, 4, 9),
    (8, 4, 10),
    (9, 5, 10),
    (10, 5, 10),
)


def _source_mode_key(clues: int, is_minimal: int) -> str:
    if is_minimal == 0 and 32 <= clues <= 36:
        return "Mode B"
    if is_minimal == 1 and 22 <= clues <= 29:
        return "Mode A"
    if is_minimal == 1 and clues <= 21:
        return "Low-Clue"
    return "Other"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _percentile(sorted_vals: list[int], q: float) -> int:
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, int(len(sorted_vals) * q))
    return sorted_vals[idx]


def _parse_thresh_triple(raw: str) -> tuple[int, int, int]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 3:
        raise ValueError(f"Expected T2,T3,T4 triple, got {raw!r}")
    vals = [int(p) for p in parts]
    if any(v < 1 for v in vals):
        raise ValueError(f"Threshold values must be >= 1, got {raw!r}")
    return (vals[0], vals[1], vals[2])


def _ascii_bar(count: int, max_count: int, width: int = 24) -> str:
    if max_count <= 0 or count <= 0:
        return ""
    n = max(1, round(width * count / max_count))
    return "#" * n


def _print_stall_histogram(label: str, vals: list[int]) -> None:
    if not vals:
        print(f"  {label}: (no samples)")
        return
    svals = sorted(vals)
    n = len(svals)
    hist = Counter(svals)
    max_c = max(hist.values())
    print(
        f"  {label} (n={n:,}): min={svals[0]} "
        f"p50={_percentile(svals, 0.50)} p75={_percentile(svals, 0.75)} "
        f"p90={_percentile(svals, 0.90)} p95={_percentile(svals, 0.95)} max={svals[-1]}"
    )
    for k in sorted(hist):
        c = hist[k]
        bar = _ascii_bar(c, max_c, width=22)
        print(f"    {k:2d}: {c:4d} ({100.0 * c / n:5.1f}%) {bar}")


def cmd_sample_run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    shard_001 = data_dir / "phase2_bank_001.sdkb"
    shard_000 = data_dir / "phase2_bank_000.sdkb"
    for p in (shard_001, shard_000):
        hdr = read_header(p)
        if hdr.dedup_mode != 0:
            raise ValueError(f"{p} has dedup_mode={hdr.dedup_mode}; expected Solution (0)")

    mode_b_pool: list[PuzzleRecord] = []
    mode_a_pool: list[PuzzleRecord] = []
    for rec in iter_records(shard_001):
        mk = _source_mode_key(rec.clues, rec.is_minimal)
        if mk == "Mode B":
            mode_b_pool.append(rec)
        elif mk == "Mode A":
            mode_a_pool.append(rec)

    low_clue_pool: list[PuzzleRecord] = [
        rec
        for rec in iter_records(shard_000)
        if _source_mode_key(rec.clues, rec.is_minimal) == "Low-Clue"
    ]

    if len(mode_b_pool) < args.n_mode_b:
        raise RuntimeError(
            f"Mode B pool too small: {len(mode_b_pool)} < {args.n_mode_b}"
        )
    if len(mode_a_pool) < args.n_mode_a:
        raise RuntimeError(
            f"Mode A pool too small: {len(mode_a_pool)} < {args.n_mode_a}"
        )
    if len(low_clue_pool) < args.n_low_clue:
        raise RuntimeError(
            f"Low-Clue pool too small: {len(low_clue_pool)} < {args.n_low_clue}"
        )

    rng = random.Random(args.seed)
    chosen: list[tuple[str, str, PuzzleRecord]] = []
    for rec in sorted(rng.sample(mode_b_pool, args.n_mode_b), key=lambda r: r.index):
        chosen.append((shard_001.name, "Mode B", rec))
    for rec in sorted(rng.sample(mode_a_pool, args.n_mode_a), key=lambda r: r.index):
        chosen.append((shard_001.name, "Mode A", rec))
    for rec in sorted(rng.sample(low_clue_pool, args.n_low_clue), key=lambda r: r.index):
        chosen.append((shard_000.name, "Low-Clue", rec))

    hashes = [rec.minlex_hash for _, _, rec in chosen]
    if len(set(hashes)) != len(hashes):
        raise RuntimeError("Duplicate minlex_hash detected across stratified sample!")

    cfg = ScorerConfig(
        max_aic_depth=args.max_aic_depth,
        debug_verify_with_oracle=True,
    )

    out_csv = Path(args.out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    rows: list[list[object]] = []
    mode_base_hist: dict[str, Counter[int]] = {}
    tech_hits: Counter[Tech] = Counter()
    total_us = 0
    invalid = 0
    t_wall0 = time.perf_counter()

    for pos, (shard_name, mode_key, rec) in enumerate(chosen, start=1):
        t0 = time.perf_counter_ns()
        res = score_puzzle(rec.cells, config=cfg)
        elapsed_us = (time.perf_counter_ns() - t0) // 1000
        total_us += elapsed_us

        if res.invalid:
            invalid += 1
        assert res.elim_steps == sum(res.stalls[2:5])
        assert res.total_steps == res.fill_steps + res.elim_steps

        mode_base_hist.setdefault(mode_key, Counter())[res.base_tier] += 1
        for tech in Tech:
            if res.technique_mask & (1 << int(tech)):
                tech_hits[tech] += 1

        rows.append(
            [
                rec.index,
                f"{rec.minlex_hash:016x}",
                rec.clues,
                rec.is_minimal,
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
                shard_name,
                mode_key,
            ]
        )

        if pos % 1000 == 0 or pos == len(chosen):
            elapsed_s = time.perf_counter() - t_wall0
            print(f"  Progress: {pos:,}/{len(chosen):,} ({elapsed_s:.1f}s elapsed)")

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(CALIBRATION_CSV_COLUMNS)
        writer.writerows(rows)

    summary_path = Path(args.summary_json) if args.summary_json else out_csv.with_name(
        out_csv.stem + "_summary.json"
    )
    summary = {
        "seed": args.seed,
        "total_puzzles": len(chosen),
        "invalid": invalid,
        "oracle_failures": 0,
        "mean_us": round(total_us / len(chosen), 2),
        "wall_seconds": round(time.perf_counter() - t_wall0, 2),
        "pools": {
            "phase2_bank_001.sdkb:Mode B": len(mode_b_pool),
            "phase2_bank_001.sdkb:Mode A": len(mode_a_pool),
            "phase2_bank_000.sdkb:Low-Clue": len(low_clue_pool),
        },
        "sampled": {
            "Mode B": args.n_mode_b,
            "Mode A": args.n_mode_a,
            "Low-Clue": args.n_low_clue,
        },
        "scorer_config": asdict(cfg),
        "base_tier_by_mode": {
            k: {str(t): v[t] for t in range(1, 6)} for k, v in sorted(mode_base_hist.items())
        },
        "tech_hits": {
            f"{int(t)}:{t.name}": tech_hits[t]
            for t in sorted(Tech, key=int)
            if tech_hits[t] > 0 or int(t) in REACHABLE_MVP_BITS
        },
    }
    with summary_path.open("w", newline="\n", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")

    print(f"Done: {len(chosen):,} puzzles, invalid={invalid}, oracle_failures=0")
    print(f"Mean time    : {total_us / len(chosen):,.1f} us/puzzle")
    print(f"CSV written  : {out_csv}")
    print(f"Summary JSON : {summary_path}")
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    csv_path = Path(args.csv)
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    n_total = len(rows)
    if n_total == 0:
        print("No rows found in CSV.")
        return 1

    by_mode: dict[str, list[dict[str, str]]] = {}
    tech_hits: Counter[int] = Counter()
    overall_base: Counter[int] = Counter()

    for r in rows:
        mk = r.get("source_mode") or _source_mode_key(int(r["clues"]), int(r["is_minimal"]))
        by_mode.setdefault(mk, []).append(r)
        bt = int(r["base_tier"])
        overall_base[bt] += 1
        mask = int(r["technique_mask_hex"], 16)
        for bit in range(32):
            if mask & (1 << bit):
                tech_hits[bit] += 1

    print(f"=== Calibration Analysis: {csv_path} (n={n_total:,}) ===")
    print("Source mode counts:", {k: len(v) for k, v in sorted(by_mode.items())})
    print()

    print("--- Base Tier Distribution (Raw, No Upgrade) ---")
    for mk in ("Mode B", "Mode A", "Low-Clue"):
        sub = by_mode.get(mk, [])
        if not sub:
            continue
        bh = Counter(int(r["base_tier"]) for r in sub)
        parts = " | ".join(
            f"T{t}={bh[t]:4d} ({100.0 * bh[t] / len(sub):5.1f}%)" for t in range(1, 6)
        )
        print(f"  {mk:<9} (n={len(sub):4d}): {parts}")
    parts_all = " | ".join(
        f"T{t}={overall_base[t]:4d} ({100.0 * overall_base[t] / n_total:5.1f}%)"
        for t in range(1, 6)
    )
    print(f"  {'ALL':<9} (n={n_total:4d}): {parts_all}")
    print()

    print("--- Stall Histograms (conditioned on base_tier) ---")
    for mk in ("Mode B", "Mode A", "Low-Clue"):
        sub = by_mode.get(mk, [])
        if not sub:
            continue
        print(f"[{mk}]")
        for bt in (2, 3, 4):
            col = f"stalls_t{bt}"
            vals = [int(r[col]) for r in sub if int(r["base_tier"]) == bt]
            _print_stall_histogram(f"base_tier={bt} {col}", vals)
        print()

    print("--- Technique Bit Coverage (Active Bits) ---")
    for t in sorted(Tech, key=int):
        bit = int(t)
        if bit in REACHABLE_MVP_BITS or bit in OPTIONAL_RARE_PIN_BITS or tech_hits[bit] > 0:
            c = tech_hits[bit]
            print(f"  bit {bit:2d} {t.name:<22}: {c:4d} ({100.0 * c / n_total:5.2f}%)")
    missing = [b for b in REACHABLE_MVP_BITS if tech_hits[b] == 0]
    print(f"Missing reachable required bits: {missing}")
    print()

    if args.candidates:
        candidates = [_parse_thresh_triple(x) for x in args.candidates]
    else:
        candidates = list(DEFAULT_CANDIDATE_THRESHOLDS)

    # Precompute bank projection weights across available modes
    active_modes = [mk for mk in ("Mode B", "Mode A", "Low-Clue") if by_mode.get(mk)]
    bank_total = sum(BANK_105K_COUNTS[mk] for mk in active_modes)

    print("--- Threshold Sweep: Upgrade Rates (% of base_tier bucket) ---")
    print(
        f"{'(T2,T3,T4)':<12} | {'ModeA T2>3':>10} {'T3>4':>7} {'T4>5':>7} | "
        f"{'17c T2>3':>8} {'T3>4':>7} {'T4>5':>7} | {'ModeB T2>3':>10}"
    )
    print("-" * 88)
    for t2, t3, t4 in candidates:
        th = (0, 0, t2, t3, t4, 0)

        def up_pct(mk: str, bt: int) -> str:
            sub = by_mode.get(mk, [])
            brows = [r for r in sub if int(r["base_tier"]) == bt]
            if not brows:
                return "   n/a"
            col = f"stalls_t{bt}"
            up = sum(1 for r in brows if int(r[col]) >= th[bt])
            return f"{100.0 * up / len(brows):5.1f}%"

        print(
            f"{str((t2, t3, t4)):<12} | {up_pct('Mode A', 2):>10} {up_pct('Mode A', 3):>7} "
            f"{up_pct('Mode A', 4):>7} | {up_pct('Low-Clue', 2):>8} "
            f"{up_pct('Low-Clue', 3):>7} {up_pct('Low-Clue', 4):>7} | "
            f"{up_pct('Mode B', 2):>10}"
        )
    print()

    print("--- Threshold Sweep: Projected final_tier Distributions ---")
    print(
        "  105k full-bank weights: Low-Clue=46,301 (44.1%), "
        "Mode A=46,957 (44.7%), Mode B=11,742 (11.2%)"
    )
    print(
        f"{'(T2,T3,T4)':<12} | {'Scope':<9} | "
        f"{'T1':>11} {'T2':>11} {'T3':>11} {'T4':>11} {'T5':>11}"
    )
    print("-" * 88)
    for t2, t3, t4 in candidates:
        th = (0, 0, t2, t3, t4, 0)
        proj = [0.0] * 6
        for mk in active_modes:
            sub = by_mode[mk]
            fh = Counter()
            for r in sub:
                bt = int(r["base_tier"])
                st = (0, 0, int(r["stalls_t2"]), int(r["stalls_t3"]), int(r["stalls_t4"]), 0)
                fh[apply_upgrade(bt, st, th)] += 1
            for t in range(1, 6):
                proj[t] += BANK_105K_COUNTS[mk] * (fh[t] / len(sub))
            if mk == "Mode A":
                cells = " ".join(
                    f"{fh[t]:4d}({100.0 * fh[t] / len(sub):4.1f}%)" for t in range(1, 6)
                )
                print(f"{str((t2, t3, t4)):<12} | {'Mode A':<9} | {cells}")
            elif mk == "Low-Clue":
                cells = " ".join(
                    f"{fh[t]:4d}({100.0 * fh[t] / len(sub):4.1f}%)" for t in range(1, 6)
                )
                print(f"{'':<12} | {'Low-Clue':<9} | {cells}")
            elif mk == "Mode B":
                cells = " ".join(
                    f"{fh[t]:4d}({100.0 * fh[t] / len(sub):4.1f}%)" for t in range(1, 6)
                )
                print(f"{'':<12} | {'Mode B':<9} | {cells}")
        proj_cells = " ".join(
            f"{round(proj[t]):5d}({100.0 * proj[t] / bank_total:4.1f}%)" for t in range(1, 6)
        )
        print(f"{'':<12} | {'105k Proj':<9} | {proj_cells}")
        print("-" * 88)

    return 0


def _format_golden_csv(rows: list[list[object]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(GOLDEN_CSV_COLUMNS)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def cmd_freeze_golden(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    cal_csv = Path(args.calibration_csv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = ScorerConfig(
        max_aic_depth=args.max_aic_depth,
        debug_verify_with_oracle=True,
    )
    th = cfg.upgrade_thresh
    print(f"Freezing golden dataset with ScorerConfig upgrade_thresh={th[2:5]}")

    with cal_csv.open("r", newline="", encoding="utf-8") as f:
        cal_rows = list(csv.DictReader(f))

    # Recompute final_tier using current ScorerConfig.upgrade_thresh
    meta_by_key: dict[tuple[str, int], dict[str, object]] = {}
    needed_indices: dict[str, set[int]] = {}
    for r in cal_rows:
        shard_name = r["source_shard"]
        orig_idx = int(r["record_idx"])
        bt = int(r["base_tier"])
        st2, st3, st4 = int(r["stalls_t2"]), int(r["stalls_t3"]), int(r["stalls_t4"])
        ft = apply_upgrade(bt, (0, 0, st2, st3, st4, 0), th)
        mask = int(r["technique_mask_hex"], 16)
        key = (shard_name, orig_idx)
        meta_by_key[key] = {
            "shard": shard_name,
            "orig_idx": orig_idx,
            "hash": r["minlex_hash"],
            "mode": r["source_mode"],
            "base_tier": bt,
            "final_tier": ft,
            "stalls": (0, 0, st2, st3, st4, 0),
            "mask": mask,
        }
        needed_indices.setdefault(shard_name, set()).add(orig_idx)

    # Ensure NAKED_QUAD (bit 10) exemplar fallback from phase2_bank_002.sdkb #436 if absent
    has_bit10 = any((int(m["mask"]) & (1 << 10)) for m in meta_by_key.values())
    if not has_bit10:
        fallback_shard = data_dir / "phase2_bank_002.sdkb"
        if fallback_shard.is_file():
            for rec in iter_records(fallback_shard):
                if rec.index == 436:
                    res436 = score_puzzle(rec.cells, config=cfg)
                    if res436.technique_mask & (1 << 10):
                        key = (fallback_shard.name, rec.index)
                        meta_by_key[key] = {
                            "shard": fallback_shard.name,
                            "orig_idx": rec.index,
                            "hash": f"{rec.minlex_hash:016x}",
                            "mode": _source_mode_key(rec.clues, rec.is_minimal),
                            "base_tier": res436.base_tier,
                            "final_tier": res436.final_tier,
                            "stalls": res436.stalls,
                            "mask": res436.technique_mask,
                        }
                        needed_indices.setdefault(fallback_shard.name, set()).add(rec.index)
                    break

    # Load corresponding raw PuzzleRecords (verify dedup_mode == 0)
    raw_records: dict[tuple[str, int], PuzzleRecord] = {}
    for shard_name, idx_set in sorted(needed_indices.items()):
        shard_path = data_dir / shard_name
        hdr = read_header(shard_path)
        if hdr.dedup_mode != 0:
            raise ValueError(f"{shard_path} has dedup_mode={hdr.dedup_mode}; expected 0")
        for rec in iter_records(shard_path):
            if rec.index in idx_set:
                raw_records[(shard_name, rec.index)] = rec

    rng = random.Random(args.seed)
    selected_keys: list[tuple[str, int]] = []
    selected_set: set[tuple[str, int]] = set()
    selected_hashes: set[str] = set()

    def _try_add(key: tuple[str, int]) -> bool:
        if key in selected_set or key not in raw_records:
            return False
        h = str(meta_by_key[key]["hash"])
        if h in selected_hashes:
            return False
        selected_set.add(key)
        selected_hashes.add(h)
        selected_keys.append(key)
        return True

    # 1a. Pin at least one exemplar per reachable required bit (rare bits first)
    all_keys = sorted(meta_by_key.keys())
    rare_first = sorted(
        REACHABLE_MVP_BITS,
        key=lambda b: sum(1 for k in all_keys if int(meta_by_key[k]["mask"]) & (1 << b)),
    )
    for bit in rare_first:
        if any(int(meta_by_key[k]["mask"]) & (1 << bit) for k in selected_keys):
            continue
        candidates = [k for k in all_keys if int(meta_by_key[k]["mask"]) & (1 << bit)]
        if not candidates:
            raise RuntimeError(f"Cannot cover reachable required bit {bit} in calibration pool")
        _try_add(candidates[0])

    # 1a-opt. Opportunistically pin rare bits (HIDDEN_QUAD, JELLYFISH, SUE_DE_COQ) if present
    for bit in OPTIONAL_RARE_PIN_BITS:
        if any(int(meta_by_key[k]["mask"]) & (1 << bit) for k in selected_keys):
            continue
        candidates = [k for k in all_keys if int(meta_by_key[k]["mask"]) & (1 << bit)]
        if candidates:
            _try_add(candidates[0])

    # 1b. Pin upgrade-boundary puzzles (stalls[bt] == thresh[bt]-1 and == thresh[bt])
    for bt in (2, 3, 4):
        for target_st in (th[bt] - 1, th[bt]):
            if target_st < 1:
                continue
            bcands = [
                k
                for k in all_keys
                if int(meta_by_key[k]["base_tier"]) == bt
                and meta_by_key[k]["stalls"][bt] == target_st
            ]
            rng.shuffle(bcands)
            added = 0
            for k in bcands:
                if _try_add(k):
                    added += 1
                    if added >= 10:
                        break

    # 2. Tier-balanced quota fill (T5 -> T4 -> T3 -> T2 -> T1) with graceful rollover
    target_total = args.target_total
    targets = {5: 150, 4: 550, 3: 500, 2: 450, 1: 350}
    if target_total != 2000:
        raise ValueError("golden freeze currently expects --target-total 2000")

    def _fill_tier(tier: int, quota: int) -> int:
        if quota <= 0:
            return 0
        taken_now = sum(1 for k in selected_keys if int(meta_by_key[k]["final_tier"]) == tier)
        need = max(0, quota - taken_now)
        if need == 0:
            return 0
        pool = [
            k
            for k in all_keys
            if k not in selected_set and int(meta_by_key[k]["final_tier"]) == tier
        ]
        # Inside Tier 5, prioritize genuine base_tier==5 cutoffs first
        if tier == 5:
            genuine = [k for k in pool if int(meta_by_key[k]["base_tier"]) == 5]
            upgraded = [k for k in pool if int(meta_by_key[k]["base_tier"]) != 5]
            rng.shuffle(genuine)
            rng.shuffle(upgraded)
            ordered = genuine + upgraded
        else:
            # Spread evenly across available source modes inside the tier
            mode_buckets: dict[str, list[tuple[str, int]]] = {}
            for k in pool:
                mode_buckets.setdefault(str(meta_by_key[k]["mode"]), []).append(k)
            for b in mode_buckets.values():
                rng.shuffle(b)
            ordered = []
            while any(mode_buckets.values()):
                for mk in ("Low-Clue", "Mode A", "Mode B", "Other"):
                    if mode_buckets.get(mk):
                        ordered.append(mode_buckets[mk].pop())

        added = 0
        for k in ordered:
            if _try_add(k):
                added += 1
                if added >= need:
                    break
        return max(0, need - added)

    # Fill hardest tier first; gracefully roll any Tier 5 shortfall into Tier 4, etc.
    for tier in (5, 4, 3, 2, 1):
        shortfall = _fill_tier(tier, targets[tier])
        if shortfall > 0:
            if tier > 1:
                print(
                    f"  Note: Tier {tier} shortfall={shortfall}; rolling over into Tier {tier - 1}"
                )
                targets[tier - 1] += shortfall
            else:
                # Final safety sweep across any remaining unselected records
                rem = [k for k in all_keys if k not in selected_set]
                rng.shuffle(rem)
                for k in rem:
                    _try_add(k)
                    if len(selected_keys) >= target_total:
                        break

    if len(selected_keys) != target_total:
        raise RuntimeError(
            f"Expected {target_total} golden records, selected {len(selected_keys)}"
        )

    # 3. Canonical ordering by (source_shard, original_record_idx)
    selected_keys.sort()
    golden_records = [raw_records[k] for k in selected_keys]

    sdkb_path = out_dir / "golden_2000.sdkb"
    csv_path = out_dir / "golden_2000_expected.csv"
    meta_path = out_dir / "golden_2000.meta.json"

    write_sdkb(sdkb_path, golden_records, dedup_mode=0, flags=0x01, zero_payload=True)
    val_errors = validate_file(sdkb_path)
    if val_errors:
        raise RuntimeError(f"golden_2000.sdkb failed validation: {val_errors[:5]}")

    # Two consecutive oracle-verified scoring runs to prove bit-exact determinism
    run_bytes: list[bytes] = []
    final_hist: Counter[int] = Counter()
    base_hist: Counter[int] = Counter()
    mode_hist: Counter[str] = Counter()
    tech_hits: Counter[Tech] = Counter()

    for run_no in (1, 2):
        rows: list[list[object]] = []
        fh: Counter[int] = Counter()
        bh: Counter[int] = Counter()
        mh: Counter[str] = Counter()
        th_hits: Counter[Tech] = Counter()

        for rec in iter_records(sdkb_path):
            res = score_puzzle(rec.cells, config=cfg)
            assert not res.invalid
            fh[res.final_tier] += 1
            bh[res.base_tier] += 1
            mh[_source_mode_key(rec.clues, rec.is_minimal)] += 1
            for tech in Tech:
                if res.technique_mask & (1 << int(tech)):
                    th_hits[tech] += 1
            rows.append(
                [
                    rec.index,
                    f"{rec.minlex_hash:016x}",
                    rec.clues,
                    rec.is_minimal,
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
                ]
            )
        encoded = _format_golden_csv(rows)
        run_bytes.append(encoded)
        print(f"  Determinism run {run_no}: sha256={_sha256_bytes(encoded)}")
        if run_no == 2:
            final_hist, base_hist, mode_hist, tech_hits = fh, bh, mh, th_hits

    if run_bytes[0] != run_bytes[1]:
        raise RuntimeError("Nondeterministic output detected between run 1 and run 2!")

    missing_bits = [b for b in REACHABLE_MVP_BITS if tech_hits[Tech(b)] == 0]
    if missing_bits:
        raise RuntimeError(f"golden_2000 missing reachable MVP bits: {missing_bits}")

    csv_path.write_bytes(run_bytes[0])
    sdkb_sha = _sha256_bytes(sdkb_path.read_bytes())
    csv_sha = _sha256_bytes(run_bytes[0])

    meta = {
        "record_count": len(golden_records),
        "dedup_mode": 0,
        "flags": 1,
        "seed": args.seed,
        "sha256_sdkb": sdkb_sha,
        "sha256_expected_csv": csv_sha,
        "csv_columns": GOLDEN_CSV_COLUMNS,
        "scorer_config": asdict(cfg),
        "source_mode_counts": dict(sorted(mode_hist.items())),
        "base_tier_hist": {str(t): base_hist[t] for t in range(1, 6)},
        "final_tier_hist": {str(t): final_hist[t] for t in range(1, 6)},
        "tech_hits": {
            f"{int(t)}:{t.name}": tech_hits[t]
            for t in sorted(Tech, key=int)
            if tech_hits[t] > 0 or int(t) in REACHABLE_MVP_BITS
        },
        "source_shards": sorted({k[0] for k in selected_keys}),
    }
    with meta_path.open("w", newline="\n", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
        f.write("\n")

    print(f"Golden frozen: {sdkb_path} ({sdkb_path.stat().st_size:,} bytes)")
    print(f"Expected CSV : {csv_path} ({len(run_bytes[0]):,} bytes, LF)")
    print(f"Metadata JSON: {meta_path}")
    print("Base tier    :", dict(sorted(base_hist.items())))
    print("Final tier   :", dict(sorted(final_hist.items())))
    print("Source modes :", dict(sorted(mode_hist.items())))
    print("Missing bits :", missing_bits)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="calibrate",
        description="Phase 4 calibration, threshold analysis & golden freeze tool",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sr = sub.add_parser("sample-run", help="P4.1 stratified 5,000-puzzle oracle run")
    p_sr.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_sr.add_argument("--out-csv", default=str(REPO_ROOT / "out" / "p4_calibration_5000.csv"))
    p_sr.add_argument("--summary-json", default=None)
    p_sr.add_argument("--n-mode-b", type=int, default=1000)
    p_sr.add_argument("--n-mode-a", type=int, default=2500)
    p_sr.add_argument("--n-low-clue", type=int, default=1500)
    p_sr.add_argument("--seed", type=int, default=42)
    p_sr.add_argument("--max-aic-depth", type=int, default=12)
    p_sr.set_defaults(func=cmd_sample_run)

    p_an = sub.add_parser("analyze", help="P4.2 offline histograms & threshold sweep")
    p_an.add_argument("csv", help="Calibration CSV path")
    p_an.add_argument(
        "--candidates",
        nargs="*",
        default=None,
        help="Optional candidate T2,T3,T4 triples (e.g. 8,5,9 8,5,10)",
    )
    p_an.set_defaults(func=cmd_analyze)

    p_fg = sub.add_parser("freeze-golden", help="P4.3 freeze golden_2000 parity dataset")
    p_fg.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p_fg.add_argument(
        "--calibration-csv",
        default=str(REPO_ROOT / "out" / "p4_calibration_5000.csv"),
    )
    p_fg.add_argument("--out-dir", default=str(REPO_ROOT / "golden"))
    p_fg.add_argument("--target-total", type=int, default=2000)
    p_fg.add_argument("--seed", type=int, default=42)
    p_fg.add_argument("--max-aic-depth", type=int, default=12)
    p_fg.set_defaults(func=cmd_freeze_golden)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

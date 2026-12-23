# Sudoku Tier-Based Difficulty Scorer

An offline human-logic Sudoku difficulty scorer built for the frozen [`.sdkb` v1](docs/SDKB_FORMAT.md) binary puzzle bank format.

## Overview

`sudoku-tier-scorer` classifies Sudoku puzzles into **5 cognitive difficulty tiers** using a **Greedy Reset Loop** and **Per-Tier Stall-Count Upgrade**:

1. **Fast / Slow Path Separation:** Exhaust all Tier 1 direct placements (`Full House`, `Naked Single`, `Hidden Single`) before escalating to Tiers 2–4. Immediately jump back to Tier 1 whenever any candidate is eliminated or digit is placed.
2. **Tier 5 Cutoff:** Since `.sdkb` puzzles are pre-verified to have unique solutions, any puzzle that stalls after exhausting Tiers 1–4 is immediately classified as Tier 5 (`TIER5_CUTOFF`), avoiding expensive Forcing Chains in the MVP.
3. **Python Prototype → Bit-Exact C++20 Port:** All logic, canonical scan orders, and solution-oracle assertions are validated in Python first, then ported bit-for-bit to multi-threaded C++20 for high-throughput batch scoring on Google Colab High-RAM CPU.
4. **Non-Destructive `.sdkb` Writeback:** Strictly preserves the 32-byte header and bytes `0..50` of every 60-byte `PuzzleRecord`, writing only the 9-byte scorer payload (`bytes 51..59`).

## Documentation

- [docs/Design.md](docs/Design.md) — Full technical design, technique catalogue, canonical scan order, and 8-phase construction plan.
- [docs/SDKB_FORMAT.md](docs/SDKB_FORMAT.md) — Frozen `.sdkb` v1 binary protocol specification and test vectors.

## `.sdkb` Scorer Payload (Bytes `51..59`)

| Offset | Type | Field | MVP Value |
| :--- | :---: | :--- | :--- |
| `51` | `uint8` | `difficulty_tier` | `final_tier` (`1..5`, or `0` if unscored/invalid) |
| `52..53` | `uint16` LE | `max_step_score` | `base_tier` (`1..5`, raw highest tier triggered) |
| `54..55` | `uint16` LE | `decayed_sum` | `stalls[base_tier]` (top-tier stall count) |
| `56..59` | `uint32` LE | `technique_mask` | 32-bit bitmask of triggered technique families |

## Repository Layout

```text
sudoku-tier-scorer/
├── README.md
├── docs/
│   ├── Design.md
│   └── SDKB_FORMAT.md
├── python/                    # Stage A: Python prototype & calibration suite
│   ├── defs.py                # Tech bit enum, Step, ScorerConfig, ScoreResult
│   ├── tables.py              # Precomputed units (27), peers (20/cell), intersections
│   ├── board.py               # 9-bit candidate BitBoard + MRV unique-solution oracle
│   ├── sdkb_io.py             # .sdkb v1 reader/validator/writer + .txt loader
│   ├── techniques/            # Tier 1–4 human-logic detectors
│   ├── scorer.py              # Greedy reset loop, stall bucketing, upgrade rule
│   ├── cli.py                 # CLI: info, selfcheck, score
│   └── tests/                 # Unit tests & oracle fuzz tests
├── data/                      # Local .sdkb test shards (git-ignored)
└── out/                       # Scored shards & companion CSVs (git-ignored)
```

*(Stage B `cpp/` and `colab/` directories will be added in Phases 5–7.)*

## Python Quickstart

Runtime code uses **Python 3.11+ standard library only** (`pytest` is the only dev dependency).

```powershell
# Install dev test runner
python -m pip install -r python/requirements-dev.txt

# Run fast unit tests
cd python
python -m pytest -q -m "not slow"

# Run full suite including oracle fuzzing on local shards in ../data/
python -m pytest -q
```

### CLI Usage

```powershell
cd python

# Inspect a .sdkb shard header, clue distribution, and format validity
python cli.py info ..\data\phase2_bank_003.sdkb

# Phase 0 self-check: solve N random records uniquely & verify non-destructive round-trip
python cli.py selfcheck ..\data\phase2_bank_003.sdkb --n 100 --seed 1

# Score a .sdkb shard or 81-char .txt file with oracle verification and CSV export
python cli.py score ..\data\phase2_bank_002.sdkb --sample 500 --seed 1 --verify-oracle --csv-out ..\out\p1_500.csv --out ..\out\p1_500.sdkb

# Print human-readable step trace for a .txt puzzle file
python cli.py score sample.txt --trace --verify-oracle
```

## Roadmap

- **Phase 0:** Python foundation (`tables`, `board` + MRV oracle, `.sdkb` I/O, CLI `info`/`selfcheck`)
- **Phase 1:** Tier 1 (Fast Path), Tier 2 (Single-Unit Eliminations), Greedy Reset Loop, CLI `score`
- **Phase 2:** Tier 3 fixed cross-unit patterns (Quads, Fish, Short Chains, Wings, Unique Rectangles)
- **Phase 3:** Tier 4 unified strong/weak link BFS (`X-Chain`, `XY-Chain`, `AIC`) & `ALS-XZ` + Tier 5 cutoff
- **Phase 4:** Stratified calibration, threshold tuning & `golden_2000` parity dataset freeze
- **Phase 5–6:** C++20 zero-allocation port, multithreading & 100% bit-exact parity gate
- **Phase 7:** Google Colab High-RAM CPU sharded batch scoring & local verification

# Sudoku Tier-Based Difficulty Scorer

An offline human-logic Sudoku difficulty scorer built for the frozen [`.sdkb` v1](docs/SDKB_FORMAT.md) binary puzzle bank format.

## Overview

`sudoku-tier-scorer` classifies Sudoku puzzles into **5 cognitive difficulty tiers** using a **Greedy Reset Loop** and **Per-Tier Stall-Count Upgrade**:

1. **Fast / Slow Path Separation:** Exhaust all Tier 1 direct placements (`Full House`, `Naked Single`, `Hidden Single`) before escalating to Tiers 2–4. Immediately jump back to Tier 1 whenever any candidate is eliminated or digit is placed.
2. **Tier 5 Cutoff:** Since `.sdkb` puzzles are pre-verified to have unique solutions, any puzzle that stalls after exhausting Tiers 1–4 is immediately classified as Tier 5 (`TIER5_CUTOFF`), avoiding expensive Forcing Chains in the MVP.
3. **Python Prototype → Bit-Exact C++20 Port:** All logic, canonical scan orders, and solution-oracle assertions are validated in Python first, then ported bit-for-bit to multi-threaded C++20 for high-throughput batch scoring on Google Colab High-RAM CPU.
4. **Non-Destructive `.sdkb` Writeback:** Strictly preserves the 32-byte header and bytes `0..50` of every 60-byte `PuzzleRecord`, writing only the 9-byte scorer payload (`bytes 51..59`).

## Documentation

- [docs/Design.md](docs/Design.md) — Full technical design (v1.2), technique catalogue, canonical scan orders, and 8-phase construction plan.
- [docs/SDKB_FORMAT.md](docs/SDKB_FORMAT.md) — Frozen `.sdkb` v1 binary protocol specification and test vectors.

## Implemented Techniques (Phases 0–3, MVP Complete)

| Tier | Status | Canonical Scan Order (MVP) |
| :---: | :---: | :--- |
| **Tier 1** | Done | `FULL_HOUSE` (0) → `NAKED_SINGLE` (1) → `HIDDEN_SINGLE` (2) *(configurable via `--hidden-single-first`)* |
| **Tier 2** | Done | `POINTING_PAIR_TRIPLE` (3) → `BOX_LINE_REDUCTION` (4) → `NAKED_PAIR` (5) → `HIDDEN_PAIR` (6) → `NAKED_TRIPLE` (7) → `HIDDEN_TRIPLE` (8) |
| **Tier 3** | Done | `X_WING` (13) → `SKYSCRAPER` (12) → `TWO_STRING_KITE` (14) → `EMPTY_RECTANGLE` (15) → `XY_WING` (17) → `W_WING` (16) → `XYZ_WING` (19) → `SWORDFISH` (18) → `UNIQUE_RECTANGLE` (9: Types 1, 2, 4; `--no-uniqueness` toggle) → `NAKED_QUAD` (10) → `HIDDEN_QUAD` (11) |
| **Tier 4** | Done | `X_CHAIN` (22) → `XY_CHAIN` (23) → `AIC` (24) → `ALS_XZ` (25) *(shortest-chain-first BFS, `--max-aic-depth`, singly & doubly linked ALS size 1..4)* |
| **Tier 5** | Done | `TIER5_CUTOFF` (31) when all Tiers 1–4 stall |

*(Optional post-MVP bits `20` `FINNED_X_WING`, `21` `JELLYFISH`, `26` `ALS_XY_WING`, and `27` `SUE_DE_COQ` are reserved in `Tech` and deferred.)*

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
│   ├── Design.md              # Technical design blueprint (v1.2)
│   └── SDKB_FORMAT.md         # Frozen .sdkb v1 specification
├── python/                    # Stage A: Python prototype & calibration suite
│   ├── defs.py                # Tech bit enum, Step, ScorerConfig, ScoreResult
│   ├── tables.py              # Units (27), peers (20/cell), box-line (54), UR_RECTS (486), 81-bit peer masks
│   ├── board.py               # 9-bit BitBoard + NS/HS-propagating MRV unique-solution oracle
│   ├── sdkb_io.py             # .sdkb v1 reader/validator/writer + .txt loader
│   ├── techniques/
│   │   ├── tier1.py           # Full House, Naked Single, Hidden Single
│   │   ├── tier2.py           # Pointing, Box/Line, Naked/Hidden Pair & Triple
│   │   ├── tier3.py           # Fish, Short Chains, Wings, UR (1/2/4), Quads
│   │   └── tier4.py           # Lazy LinkGraph BFS (X/XY/AIC) + Singly/Doubly-Linked ALS-XZ
│   ├── scorer.py              # Greedy reset loop, stall bucketing, upgrade rule
│   ├── cli.py                 # CLI: info, selfcheck, score
│   └── tests/                 # Unit tests & oracle fuzz tests (55 tests)
├── data/                      # Local .sdkb test shards (git-ignored)
└── out/                       # Scored shards & companion CSVs (git-ignored)
```

*(Stage B `cpp/` and `colab/` directories will be added in Phases 5–7.)*

## Python Quickstart

Runtime code uses **Python 3.11+ standard library only** (`pytest` is the only dev dependency).

```powershell
# Install dev test runner
python -m pip install -r python/requirements-dev.txt

# Run fast unit tests (52 tests)
cd python
python -m pytest -q -m "not slow"

# Run full suite including 5,500-puzzle cumulative oracle fuzzing on local shards in ../data/ (55 tests)
python -m pytest -q
```

### CLI Usage

```powershell
cd python

# Inspect a .sdkb shard header, clue distribution, and format validity
python cli.py info ..\data\phase2_bank_003.sdkb

# Phase 0 self-check: solve N random records uniquely & verify non-destructive round-trip
python cli.py selfcheck ..\data\phase2_bank_003.sdkb --n 100 --seed 1

# Score a .sdkb shard (with mode filter, oracle verification, technique stats, and CSV/SDKB output)
python cli.py score ..\data\phase2_bank_002.sdkb --mode-filter A --sample 1000 --seed 1 --verify-oracle --tech-stats --csv-out ..\out\p2_mode_a_1000.csv

# Score a 17-clue shard and write updated .sdkb copy-out (or use --in-place)
python cli.py score ..\data\royle17_puzzle_dedup.sdkb --sample 1000 --seed 1 --verify-oracle --tech-stats --out ..\out\p2_royle17_1000.sdkb

# Print human-readable Tier 2+ step trace for a .txt puzzle file
# (supports --trace-all, --no-uniqueness, --hidden-single-first, --max-aic-depth)
python cli.py score sample.txt --trace --verify-oracle
```

## Roadmap

- [x] **Phase 0:** Python foundation (`tables`, `board` + MRV oracle, `.sdkb` I/O, CLI `info`/`selfcheck`)
- [x] **Phase 1:** Tier 1 (Fast Path), Tier 2 (Single-Unit Eliminations), Greedy Reset Loop, CLI `score`
- [x] **Phase 2:** Tier 3 fixed cross-unit patterns (X-Wing, Skyscraper, 2-String Kite, Empty Rectangle, XY/W/XYZ-Wing, Swordfish, UR 1/2/4, Naked/Hidden Quads) — verified with 0 oracle failures across 2,000+ Mode A & Royle 17 puzzles
- [x] **Phase 3:** Tier 4 unified strong/weak link BFS (`X-Chain`, `XY-Chain`, `AIC`) & singly/doubly-linked `ALS-XZ` + Tier 5 cutoff — verified with 0 oracle failures across 3,000 stratified puzzles (Mode B, Mode A, Royle 17)
- [ ] **Phase 4:** Stratified calibration, threshold tuning & `golden_2000` parity dataset freeze
- [ ] **Phase 5–6:** C++20 zero-allocation port, multithreading & 100% bit-exact parity gate
- [ ] **Phase 7:** Google Colab High-RAM CPU sharded batch scoring & local verification

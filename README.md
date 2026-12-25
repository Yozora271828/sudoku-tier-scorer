# Sudoku Tier-Based Difficulty Scorer

An offline human-logic Sudoku difficulty scorer built for the frozen [`.sdkb` v1](docs/SDKB_FORMAT.md) binary puzzle bank format.

## Overview

`sudoku-tier-scorer` classifies Sudoku puzzles into **5 cognitive difficulty tiers** using a **Greedy Reset Loop** and **Per-Tier Stall-Count Upgrade**:

1. **Fast / Slow Path Separation:** Exhaust all Tier 1 direct placements (`Full House`, `Naked Single`, `Hidden Single`) before escalating to Tiers 2–4. Immediately jump back to Tier 1 whenever any candidate is eliminated or digit is placed.
2. **Tier 5 Cutoff:** Since `.sdkb` puzzles are pre-verified to have unique solutions, any puzzle that stalls after exhausting Tiers 1–4 is immediately classified as Tier 5 (`TIER5_CUTOFF`), avoiding expensive Forcing Chains in the MVP.
3. **Python Prototype → Bit-Exact C++20 Port:** All logic, canonical scan orders, and solution-oracle assertions are validated in Python first, then ported bit-for-bit to multi-threaded C++20 for high-throughput batch scoring on Google Colab High-RAM CPU.
4. **Non-Destructive `.sdkb` Writeback:** Strictly preserves the 32-byte header and bytes `0..50` of every 60-byte `PuzzleRecord`, writing only the 9-byte scorer payload (`bytes 51..59`).

## Documentation

- [docs/Design.md](docs/Design.md) — Full technical design (v1.6), technique catalogue, canonical scan orders, calibrated upgrade thresholds `(8, 5, 9)`, and 8-phase construction plan.
- [docs/SDKB_FORMAT.md](docs/SDKB_FORMAT.md) — Frozen `.sdkb` v1 binary protocol specification and test vectors.
- [golden/](golden/) — Frozen 2,000-puzzle `dedup_mode = 0` C++20 parity contract (`golden_2000.sdkb`, `golden_2000_expected.csv`, `golden_2000.meta.json`), regenerated with exemplars covering bits `0..10`, `12..27`, and `31`.

## Canonical Technique Scan Order (`SCAN_ORDER`)

The engine uses a **Greedy Reset Loop**: it exhausts all **Tier 1** placements first, then escalates strictly through **Tier 2 → Tier 3 → Tier 4** in the exact order below. Whenever any Tier 2–4 step eliminates a candidate or places a digit, the engine increments `stalls[tier]`, sets the corresponding `technique_mask` bit, and immediately resets back to **Step 1 (Tier 1)**. If Tiers 1–4 all stall with empty cells remaining, the puzzle terminates at **Tier 5 (`TIER5_CUTOFF`)**.

| Order | Tier | Bit | Technique | Sub-Detectors / Internal Scan Order & Notes |
| :---: | :---: | :---: | :--- | :--- |
| `1` | **T1** | `0` | `FULL_HOUSE` | Units `r1..r9 → c1..c9 → b1..b9` |
| `2` | **T1** | `1` | `NAKED_SINGLE` | Cells `0..80` *(swaps with `HIDDEN_SINGLE` when `--hidden-single-first` is set)* |
| `3` | **T1** | `2` | `HIDDEN_SINGLE` | Units `r1..r9 → c1..c9 → b1..b9`, digits `1..9` |
| `4` | **T2** | `3` | `POINTING_PAIR_TRIPLE` | Boxes `b1..b9`, digits `1..9`, row-confined then col-confined (`Pointing Pair` / `Pointing Triple`) |
| `5` | **T2** | `4` | `BOX_LINE_REDUCTION` | Rows `r1..r9` then cols `c1..c9`, digits `1..9` |
| `6` | **T2** | `5` | `NAKED_PAIR` | Units `r1..r9 → c1..c9 → b1..b9` |
| `7` | **T2** | `6` | `HIDDEN_PAIR` | Units `r1..r9 → c1..c9 → b1..b9` |
| `8` | **T2** | `7` | `NAKED_TRIPLE` | Units `r1..r9 → c1..c9 → b1..b9` |
| `9` | **T2** | `8` | `HIDDEN_TRIPLE` | Units `r1..r9 → c1..c9 → b1..b9` |
| `10` | **T3** | `13` | `X_WING` | 2-Fish (row-based then col-based) |
| `11` | **T3** | `12` | `SKYSCRAPER` | Row-based then col-based |
| `12` | **T3** | `14` | `TWO_STRING_KITE` | Digit-major box-intersection strong links |
| `13` | **T3** | `15` | `EMPTY_RECTANGLE` | Boxes `b1..b9`, row/col conjugate pairs |
| `14` | **T3** | `17` | `XY_WING` | Pivot + two bivalue pincers |
| `15` | **T3** | `16` | `W_WING` | Identical bivalue pair connected by a strong link |
| `16` | **T3** | `19` | `XYZ_WING` | 3-cell XYZ-Wing *(shares bit `19` with `WXYZ_WING`)* |
| `17` | **T3** | `18` | `SWORDFISH` | 3-Fish (row-based then col-based) |
| `18` | **T3** | `20` | `FINNED_X_WING` | Finned / Sashimi X-Wing (row-based then col-based; shares bit `20` with `FINNED_SWORDFISH`) |
| `19` | **T3** | `20` | `FINNED_SWORDFISH` | Finned / Sashimi Swordfish (row-based then col-based; shares bit `20` with `FINNED_X_WING`) |
| `20` | **T3** | `21` | `JELLYFISH` | 4-Fish (row-based then col-based) |
| `21` | **T3** | `9` | `UNIQUE_RECTANGLE` | `UR Type 1 → Type 2 → Type 3 → Type 4 → Type 5 → Type 6 → Hidden UR → 6-Cell Unique Loop (Types 1–4)` *(disabled by `--no-uniqueness`)* |
| `22` | **T3** | `19` | `WXYZ_WING` | 4-cell WXYZ-Wing *(scanned after `UNIQUE_RECTANGLE` and before `NAKED_QUAD`; shares bit `19` with `XYZ_WING`)* |
| `23` | **T3** | `10` | `NAKED_QUAD` | Units `r1..r9 → c1..c9 → b1..b9` |
| `24` | **T3** | `11` | `HIDDEN_QUAD` | Units `r1..r9 → c1..c9 → b1..b9` |
| `25` | **T4** | `22` | `X_CHAIN` | Single-digit strong/weak BFS (shortest first, `--max-aic-depth`, open / CNL ring / self-confirm; shares bit `22` with `GROUPED_X_CHAIN`) |
| `26` | **T4** | `22` | `GROUPED_X_CHAIN` | Single-digit + box-line group nodes BFS (shortest first, open / CNL ring / self-confirm; shares bit `22` with `X_CHAIN`) |
| `27` | **T4** | `23` | `XY_CHAIN` | Bivalue-cell chain BFS (shortest first, open / CNL ring / self-confirm) |
| `28` | **T4** | `24` | `AIC` | General Alternating Inference Chain BFS (shortest first, open / CNL ring / self-confirm) |
| `29` | **T4** | `25` | `ALS_XZ` | Size `1..4` ALS pairs (`Singly-linked` & `Doubly-linked`) |
| `30` | **T4** | `27` | `SUE_DE_COQ` | Classic & Extended Sue de Coq (`\|I\| ∈ {2, 3}`) |
| `31` | **T4** | `26` | `ALS_XY_WING` | Size `1..4` ALS triples `(C, A, B)` *(scanned after `SUE_DE_COQ`)* |
| `32` | **T5** | `31` | `TIER5_CUTOFF` | Triggered when all Tiers 1–4 stall *(bits `28..30` reserved for future Forcing Chains)* |

## `.sdkb` Scorer Payload (Bytes `51..59`)

| Offset | Type | Field | MVP Value |
| :--- | :---: | :--- | :--- |
| `51` | `uint8` | `difficulty_tier` | `final_tier` (`1..5`, or `0` if unscored/invalid) |
| `52..53` | `uint16` LE | `max_step_score` | `base_tier` (`1..5`, raw highest tier triggered) |
| `54..55` | `uint16` LE | `decayed_sum` | `stalls[base_tier]` (top-tier stall count) |
| `56..59` | `uint32` LE | `technique_mask` | 32-bit bitmask of triggered technique families |

## Calibrated Stall-Count Upgrade Thresholds (Phase 4)

A puzzle upgrades by at most **+1 tier** when `stalls[base_tier] >= upgrade_thresh[base_tier]` (Tier 1 never upgrades; Tier 5 stays 5). Calibrated on a 5,000-puzzle stratified `dedup_mode = 0` sample (`upgrade_thresh = (0, 0, 8, 5, 9, 0)`):

| `base_tier` | Threshold | Upgrades To | Mode A Upgrade Rate | 17-Clue Upgrade Rate |
| :---: | :---: | :---: | :---: | :---: |
| **Tier 2** | `>= 8` | Tier 3 | `8.8%` | `15.3%` |
| **Tier 3** | `>= 5` | Tier 4 | `14.3%` | `2.4%` |
| **Tier 4** | `>= 9` | Tier 5 | `11.7%` | `2.7%` |

105k full-bank weighted projection (`Low-Clue 46,301 / Mode A 46,957 / Mode B 11,742`): **`T1: 49.5% | T2: 22.2% | T3: 17.7% | T4: 8.8% | T5: 1.9%`**.

## Repository Layout

```text
sudoku-tier-scorer/
├── .gitattributes             # Pins golden/ CSV/JSON to LF and .sdkb to binary
├── README.md
├── docs/
│   ├── Design.md              # Technical design blueprint (v1.6)
│   └── SDKB_FORMAT.md         # Frozen .sdkb v1 specification
├── golden/                    # Frozen Stage A -> Stage B parity contract
│   ├── golden_2000.sdkb       # 2,000 dedup_mode=0 unscored puzzles (120,032 B)
│   ├── golden_2000_expected.csv # 14-column deterministic LF expected outputs
│   └── golden_2000.meta.json  # Frozen ScorerConfig, SHA-256 digests & counts
├── python/                    # Stage A: Python prototype & calibration suite
│   ├── defs.py                # Tech bit enum, Step, ScorerConfig, ScoreResult
│   ├── tables.py              # Units (27), peers (20/cell), box-line (54), UR_RECTS (486), 81-bit peer masks
│   ├── board.py               # 9-bit BitBoard + NS/HS-propagating MRV unique-solution oracle
│   ├── sdkb_io.py             # .sdkb v1 reader/validator/writer + write_sdkb + .txt loader
│   ├── techniques/
│   │   ├── tier1.py           # Full House, Naked Single, Hidden Single
│   │   ├── tier2.py           # Pointing, Box/Line, Naked/Hidden Pair & Triple
│   │   ├── tier3.py           # Fish, Finned Fish, Jellyfish, Short Chains, Wings (XY/W/XYZ/WXYZ), UR 1-6/Hidden/UL-6, Quads
│   │   └── tier4.py           # Lazy LinkGraph BFS (X/Grouped X/XY/AIC + CNL), ALS-XZ, Sue de Coq, ALS-XY-Wing
│   ├── scorer.py              # Greedy reset loop, stall bucketing, upgrade rule
│   ├── calibrate.py           # Phase 4: sample-run, analyze & freeze-golden
│   ├── batch_runner.py        # Phase 7: sharded score/verify/summarize + atomic checkpointing
│   ├── cli.py                 # CLI: info, selfcheck, score
│   └── tests/                 # Unit, golden parity, batch runner & oracle fuzz tests (75 tests)
├── cpp/                       # Stage B: Zero-allocation multi-threaded C++20 engine
│   ├── CMakeLists.txt         # C++20 build (SCORER_DEBUG_ORACLE, SCORER_NATIVE_ARCH, Threads)
│   ├── include/
│   │   ├── core/              # cell_mask.hpp (81-bit), tables.hpp (consteval), board.hpp, solver.hpp
│   │   ├── storage/sdkb.hpp   # .sdkb v1 reader/validator/atomic copy-out & in-place writer
│   │   └── scorer/            # types.hpp, tier1..4.hpp (Tier4Workspace), engine.hpp (score_batch)
│   ├── src/                   # Core, storage, Tiers 1–4, multi-threaded engine & CLI (main.cpp)
│   └── tests/                 # test_core_and_sdkb, test_techniques, test_parity (2,000/2,000 gate)
├── colab/
│   └── run_colab_scoring.ipynb # Phase 7: High-RAM CPU Colab build, parity gate & sharded Drive runner
├── data/                      # Local .sdkb test shards (git-ignored)
└── out/                       # Scored shards & companion CSVs (git-ignored)
```

## C++20 Production Engine Quickstart

Requires a standard C++20 compiler (`MSVC 2022`, `GCC 11+`, or `Clang 14+`) with `<bit>` and `<thread>`.

```powershell
# Windows (MSVC 2022 + Ninja + CMake)
cmd /c 'call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul && cmake -S cpp -B cpp/build -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build cpp/build && ctest --test-dir cpp/build --output-on-failure'

# Optional: enable compile-time oracle assertions & host SIMD/BMI instructions
#   -DSCORER_DEBUG_ORACLE=ON -DSCORER_NATIVE_ARCH=ON

# Linux / Google Colab direct g++ build (zero CMake-only macros)
# g++ -O3 -march=native -std=c++20 -Wall -Wextra -Wpedantic -pthread \
#   -Icpp/include cpp/src/main.cpp cpp/src/core/solver.cpp cpp/src/storage/sdkb.cpp \
#   cpp/src/scorer/tier1.cpp cpp/src/scorer/tier2.cpp cpp/src/scorer/tier3.cpp \
#   cpp/src/scorer/tier4.cpp cpp/src/scorer/engine.cpp -o sudoku-scorer
```

### C++20 CLI Usage (`sudoku-scorer`)

```powershell
# Inspect a .sdkb shard
.\cpp\build\sudoku-scorer.exe info golden\golden_2000.sdkb

# Full 2,000-puzzle golden parity gate with oracle verification (default: --threads 0 = auto)
.\cpp\build\sudoku-scorer.exe verify-parity golden\golden_2000.sdkb golden\golden_2000_expected.csv --verify-oracle

# Multi-threaded batch scoring with atomic copy-out .sdkb writeback & companion CSV
.\cpp\build\sudoku-scorer.exe score data\phase2_bank_002.sdkb --out out\scored_002.sdkb --csv-out out\scored_002.csv --tech-stats --threads 0

# Single-threaded latency run or step-by-step Tier 2+ trace
.\cpp\build\sudoku-scorer.exe score sample.txt --trace --threads 1 --verify-oracle
```

**Verified Phase 6–7 Performance (Local 4-Thread Windows MSVC 19.44 Release, `/O2`):**
- `golden_2000.sdkb` (hard-skewed: 24.5% Tier 4/5): **2,000/2,000 bit-exact parity**, **0 oracle violations**, identical `.sdkb` SHA-256 across `--threads 1` and `--threads 0`; **500.1 µs/puzzle effective** (`1,999 puzzles/s` warm 4T; `1,687.8 µs/puzzle` single-threaded).
- `data/phase2_bank_002.sdkb` (5,000 real mixed puzzles): **461.4 µs/puzzle effective** (`2,167 puzzles/s`, `2.31 s` total wall time on 4T).
- `data/40k_test.sdkb` (40,000 puzzles, **`--verify-oracle` ON**, 4T): **21.16 s** (`1,891 puzzles/s`), **0 oracle violations**, all **29/29** technique bits (`0..27, 31`) hit, and downstream `sudoku_factory stats` + `verify` passed.

## Phase 7: Google Colab Batch Scoring & Downstream Verification

1. **Google Colab (`colab/run_colab_scoring.ipynb`)**:
   - Open [colab/run_colab_scoring.ipynb](colab/run_colab_scoring.ipynb) with **Runtime → Change runtime type → CPU (High-RAM)** (Cell 2 enforces a GPU guard).
   - Set `GIT_REPO_URL` (default `REPO_SOURCE = "git"`, or switch to `"drive"`), `INPUT_PATH` (single `.sdkb` file or shard directory on Drive), and `OUTPUT_DIR` (`VERIFY_ORACLE = True` by default).
   - Run Cells 1–7 to compile with `g++ -O3 -march=native -std=c++20 -Wall -Wextra -Wpedantic -pthread`, pass the mandatory `2,000/2,000` parity gate, score shards with local SSD staging + atomic commit (`.csv` first, `.sdkb` marker last) + idempotent resume, and emit `bank_summary.json` / `bank_summary.md`.
2. **Local Batch Orchestration & Downstream `sudoku_factory` Audit (`python/batch_runner.py`)**:
   ```powershell
   # Score a single .sdkb file or directory of shards (oracle ON by default, idempotent resume)
   python python/batch_runner.py score --scorer cpp/build/sudoku-scorer.exe --input data/40k_test.sdkb --output-dir out/p7_40k_test --threads 0

   # Generate bank_summary.json & bank_summary.md (supports offline --preview-thresh T2,T3,T4)
   python python/batch_runner.py summarize --output-dir out/p7_40k_test

   # Independent byte-exact audit + downstream sudoku-generator verification
   python python/batch_runner.py verify --input data/40k_test.sdkb --output-dir out/p7_40k_test --generator-bin D:\projects\sudoku-generator --factory-sample 2000
   ```

## Python Quickstart

Runtime code uses **Python 3.11+ standard library only** (`pytest` is the only dev dependency).

```powershell
# Install dev test runner
python -m pip install -r python/requirements-dev.txt

# Run fast unit & golden smoke tests (68 tests)
cd python
python -m pytest -q -m "not slow"

# Run full suite including golden_2000 full parity & 5,500-puzzle oracle fuzzing (72 tests)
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
# (supports --trace-all, --no-uniqueness, --hidden-single-first, --max-aic-depth, --upgrade-thresh, --mode-filter L)
python cli.py score sample.txt --trace --verify-oracle

# Phase 4 calibration & golden parity dataset workflow
python calibrate.py sample-run --out-csv ..\out\p4_calibration_5000.csv --seed 42
python calibrate.py analyze ..\out\p4_calibration_5000.csv
python calibrate.py freeze-golden --calibration-csv ..\out\p4_calibration_5000.csv --out-dir ..\golden --seed 42
```

## Roadmap

- [x] **Phase 0:** Python foundation (`tables`, `board` + MRV oracle, `.sdkb` I/O, CLI `info`/`selfcheck`)
- [x] **Phase 1:** Tier 1 (Fast Path), Tier 2 (Single-Unit Eliminations), Greedy Reset Loop, CLI `score`
- [x] **Phase 2:** Tier 3 fixed cross-unit patterns (X-Wing, Skyscraper, 2-String Kite, Empty Rectangle, XY/W/XYZ/WXYZ-Wing, Swordfish, Finned/Sashimi X-Wing & Swordfish, Jellyfish, UR 1–6 / Hidden UR / 6-Cell Unique Loop, Naked/Hidden Quads) — verified with 0 oracle failures across 2,000+ Mode A & Royle 17 puzzles
- [x] **Phase 3:** Tier 4 unified strong/weak link BFS (`X-Chain`, `Grouped X-Chain`, `XY-Chain`, `AIC`, all with Continuous Nice Loop ring upgrades), singly/doubly-linked `ALS-XZ`, classic/extended `Sue de Coq`, and `ALS-XY-Wing` + Tier 5 cutoff — verified with 0 oracle failures across 3,000 stratified puzzles (Mode B, Mode A, Royle 17)
- [x] **Phase 4:** Stratified 5,000-puzzle calibration (`upgrade_thresh=(0, 0, 8, 5, 9, 0)`), 40k SE-alignment benchmark (`Spearman = 0.9297`, `0` `hard`-bucket Tier 5 puzzles), and regenerated `golden_2000` parity contract (`dedup_mode = 0`, two-run identical SHA-256, pinning bits `0..10`, `12..27`, `31`)
- [x] **Phase 5:** C++20 core (`CellMask`, `consteval` tables, `Board`, MRV oracle), `.sdkb` v1 atomic I/O, Tiers 1–3 detectors, CLI (`info`/`score`/`verify-parity`), and `1,511/1,511` Tier 1–3 golden parity (`0` warnings, `0` oracle violations)
- [x] **Phase 6:** C++20 Tier 4 engine (flat per-thread `Tier4Workspace`, Unified BFS + CNL, `Grouped X-Chain`, `ALS-XZ`, `Sue de Coq`, CSR `ALS-XY-Wing`), lock-free `std::thread` chunk-stealing batch runner (`--threads 0` auto default), **2,000/2,000 bit-exact full golden parity** (`0` oracle violations, bit-identical ST/MT `.sdkb` SHA-256, `461–500 µs/puzzle` effective on 4T)
- [x] **Phase 7:** Google Colab High-RAM CPU batch runner ([colab/run_colab_scoring.ipynb](colab/run_colab_scoring.ipynb)), shared atomic checkpointing & auditing CLI ([python/batch_runner.py](python/batch_runner.py)), unit tests, and end-to-end oracle + downstream `sudoku_factory` verification on `data/40k_test.sdkb` (40,000 records, 21.16 s on 4T, 0 oracle violations, 29/29 technique bits hit) & canonical `phase2_bank_003.sdkb` (`verify --sample 2000` passed)

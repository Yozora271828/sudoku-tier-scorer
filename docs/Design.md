# Sudoku Tier-Based Difficulty Scorer — Technical Design & Implementation Plan

> **Document Version:** 1.3  
> **Workflow:** Python Prototype & Validation → C++20 Production Port → Google Colab Batch Execution  
> **Target Protocol:** `.sdkb` v1 (60-byte `PuzzleRecord`, read-only bytes `0..50`, writable scorer payload bytes `51..59`)

---

## 1. Executive Summary & Design Goals

This document specifies the architecture, execution flow, technique taxonomy, binary protocol mapping, and phased construction plan for an offline **Sudoku Tier-Based Difficulty Scorer** (`sudoku-scorer`).

Rather than starting with complex heuristic weights and decay curves, the Minimum Viable Product (MVP) adopts a **Pure Tier-Based Classification with Stall-Count Upgrade** strategy:

1. **Python-First Prototyping:** Implement and verify all human-logic techniques, the greedy reset loop, and the solution-oracle assertions in Python for rapid iteration and debugging.
2. **Bit-Exact C++20 Port:** Port the validated logic to zero-allocation, bitmask-accelerated C++20 (`BitBoard`, compile-time topology tables, lock-free multithreading) for high-throughput offline scoring on **Google Colab High-RAM CPU**.
3. **Greedy Reset Loop (Fast/Slow Path Separation):** Exhaust all Tier 1 basic placements first; escalate to Tiers 2–4 only when stalled; immediately jump back to Tier 1 the moment any candidate is eliminated or any digit is placed.
4. **Tier 5 Cutoff Optimization:** Because all `.sdkb` puzzles are pre-verified to have a unique solution, any puzzle that stalls after exhausting Tiers 1–4 is immediately classified as **Tier 5** and terminated—eliminating the need to implement expensive Forcing Chains in the MVP.
5. **Non-Destructive `.sdkb` Integration:** Strictly preserve the 32-byte file header and the first 51 bytes of every 60-byte `PuzzleRecord`, writing only the 9-byte scorer payload so downstream `sudoku_factory stats` and `verify` tools remain 100% compatible.

---

## 2. System Architecture & Detailed Flowcharts

### 2.1 High-Level Pipeline (Python Prototype → C++20 Colab Production)

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                        STAGE A: PYTHON PROTOTYPE                             │
│  [.sdkb / 81-char .txt] ──► Python Bitmask Board + Solution Oracle           │
│                         ──► Tiers 1–4 Logic Engine + Per-Tier Stall Counter  │
│                         ──► Golden Validation Set (1k–5k puzzles + JSON/CSV) │
└─────────────────────────────────────┬────────────────────────────────────────┘
                                      │ Bit-Exact Parity Gate (100% Match)
                                      ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                      STAGE B: C++20 PRODUCTION ENGINE                        │
│  [Google Drive .sdkb Shards] ──► C++20 Multi-Threaded Scorer (-O3, CPU-only) │
│                              ──► In-Place / Copy-Out 9-Byte Payload Writeback│
│                              ──► Companion Analytics .csv + Checkpoint Log   │
│                              ──► Local Verification (sudoku_factory verify)  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Core Scoring Loop Flowchart (Mermaid)

```mermaid
flowchart TD
    Start([Load 81-Cell Puzzle from .sdkb / .txt]) --> Init[Initialize BitBoard Candidates\nReset stalls[2..5] = 0, base_tier = 1, mask = 0]
    Init --> Oracle{Debug / Test Mode?}
    Oracle -- Yes --> SolveOracle[Run Backtracking Solver\nStore Unique Solution S]
    Oracle -- No --> T1
    SolveOracle --> T1

    subgraph FastPath [Phase 1: Tier 1 Fast Path — Direct Placements]
        T1[Scan Tier 1 in Order:\n1. Full House\n2. Naked Single\n3. Hidden Single] --> T1Hit{Found Placement?}
        T1Hit -- Yes --> T1Assert[Debug Assert: digit == S[cell]]
        T1Assert --> T1Apply[Place Digit & Clear Peer Candidates\nfill_steps++, Set mask bit]
        T1Apply --> SolvedCheck{empty_cells == 0?}
        SolvedCheck -- Yes --> Finalize
        SolvedCheck -- No --> T1
    end

    T1Hit -- No (Stalled) --> T2

    subgraph SlowPath [Phase 2: Tiers 2–4 Slow Path — Eliminations & Patterns]
        T2[Scan Tier 2 — Single-Unit Eliminations:\nPointing, Box/Line, Naked/Hidden Pair & Triple] --> T2Hit{Progress?}
        T2Hit -- Yes --> T2Rec[Assert Safe Elim\nstalls[2]++, base_tier = max(base_tier, 2)\nSet mask bit, elim_steps++]
        T2Rec --> T1

        T2Hit -- No --> T3[Scan Tier 3 — Fixed Cross-Unit Patterns:\nX-Wing, Skyscraper, 2-String Kite, ER,\nXY/XYZ/W-Wing, Swordfish, UR 1/2/4, Quads]
        T3 --> T3Hit{Progress?}
        T3Hit -- Yes --> T3Rec[Assert Safe Elim\nstalls[3]++, base_tier = max(base_tier, 3)\nSet mask bit, elim_steps++]
        T3Rec --> T1

        T3Hit -- No --> LazyBuild[Lazy Build Auxiliary Views:\nStrong/Weak Link Bipartite Graph + ALS List]
        LazyBuild --> T4[Scan Tier 4 — Dynamic Chains & ALS:\nUnified BFS (X-Chain, XY-Chain, AIC), ALS-XZ]
        T4 --> T4Hit{Progress?}
        T4Hit -- Yes --> T4Rec[Assert Safe Elim\nstalls[4]++, base_tier = max(base_tier, 4)\nSet mask bit, elim_steps++]
        T4Rec --> T1
    end

    T4Hit -- No (Tier 5 Cutoff) --> T5Cut[base_tier = 5, stalls[5] = 1\nSet TIER5_CUTOFF bit in mask]
    T5Cut --> Finalize

    Finalize[Compute final_tier via Stall-Count Upgrade Rule:\nfinal_tier = base_tier\nif base_tier in {2,3,4} and stalls[base_tier] >= threshold[base_tier]:\n    final_tier = min(5, base_tier + 1)]
    Finalize --> Emit([Write 9-Byte .sdkb Payload & Optional CSV Row])
```

### 2.3 Core Loop Execution Rules (Invariants)

1. **Immediate Fast-Path Reset:** The moment any Tier 2, Tier 3, or Tier 4 technique removes at least 1 candidate (or places 1 digit), execution MUST `continue` directly back to Tier 1. Never scan multiple slow-path techniques before exhausting newly exposed singles.
2. **Lazy Heavy-Structure Construction:** Do NOT construct the strong/weak link adjacency graph or enumerate Almost Locked Sets (ALS) until both Tier 1 and Tier 2 and Tier 3 have stalled. This keeps 85–90% of puzzles completely free of graph overhead.
3. **Zero-False-Elimination Oracle (Debug Mode):** On every step `Step(placements, eliminations)`, assert:
   - Every `(cell, digit)` in `placements` satisfies `digit == S[cell]`.
   - No `(cell, digit)` in `eliminations` satisfies `digit == S[cell]`.
   - Every step makes strictly positive progress (removes at least 1 existing candidate or fills at least 1 empty cell) to guarantee loop termination.
4. **One-Pattern-Per-Step & Canonical Scan Order:** Every detector returns at most one `Step`—the **first** valid pattern found in canonical order (`unit 0..26` where `0..8` = rows, `9..17` = cols, `18..26` = boxes; `cell 0..80`; `digit 1..9`; eliminations sorted by `(cell, digit)`). Hidden Single scans unit-major (`unit 0..26 → digit 1..9`). After applying any step (including each Tier 1 placement), restart from `FULL_HOUSE`. Slow-path steps that return `placements` (e.g., Tier 4 self-confirming odd cycles) are still recorded under `stalls[tier] += 1` and `elim_steps += 1` (never `fill_steps`), preserving `elim_steps == stalls_t2 + stalls_t3 + stalls_t4`, and exit cleanly if `empty_cells == 0`.
5. **Single-Unit Subset Scope:** For Naked Pairs/Triples (and Quads), candidates are eliminated **only from other cells in the unit currently being scanned**. If the subset cells also share a second unit (e.g., line + box), any eliminations in that second unit are discovered naturally on a subsequent step.
6. **Invalid / Non-Unique Puzzle Policy:** In normal mode, conflicting givens or a board contradiction emit a warning and write an all-zero unscored payload `(0, 0, 0, 0)`. In Debug / Oracle mode, unsolvable or non-unique puzzles raise a hard error.

---

## 3. Tier Classification & Stall-Count Upgrade Specification

### 3.1 Stall Counting Semantics

- **What counts as 1 stall:** Tier 1 placements (`Full House`, `Naked Single`, `Hidden Single`) are routine work and do **not** count as stalls. Whenever the solver stalls in Tier 1 and successfully applies a Tier 2, 3, or 4 technique, increment `stalls[tier] += 1`.
- **Granularity:** One logical pattern discovery = **1 stall**, regardless of whether that pattern eliminates 1 candidate or 6 candidates simultaneously.
- **Per-Tier Bucketing:** Maintain `uint16_t stalls[6] = {0}` (indexed `1..5`) rather than a single flat counter, preventing low-tier stalls from distorting high-tier classification.

### 3.2 Upgrade Guardrails (Calibrated in Phase 4)

To prevent tier inversion (e.g., a puzzle with many Tier 2 pairs jumping straight to Tier 4), apply three strict guardrails:

1. **Single-Step Upgrade Cap:** A puzzle may upgrade by **at most +1 tier** above its `base_tier` (`final_tier <= min(5, base_tier + 1)`).
2. **Top-Tier Bucket Only:** Only evaluate `stalls[base_tier]` against the upgrade threshold. Lower-tier stalls do not accumulate toward upgrading a higher `base_tier`.
3. **Calibrated Thresholds `(0, 0, 8, 5, 9, 0)` (Validated on 5,000 Stratified Puzzles, Tunable Post-Hoc):**

| `base_tier` | Condition to Upgrade | Resulting `final_tier` | Calibration Rationale (5k Stratified Run) |
| :--- | :--- | :--- | :--- |
| **Tier 1** | Never upgrades | **1** | Pure singles puzzles remain Easy regardless of empty cell count. |
| **Tier 2** | `stalls[2] >= 8` | **3** | Upgrades ~8.8% of Mode A / ~15.3% of 17-clue Tier 2 puzzles (near p90). |
| **Tier 3** | `stalls[3] >= 5` | **4** | Upgrades ~6.3% of Mode A / ~1.1% of 17-clue Tier 3 puzzles (near p95). |
| **Tier 4** | `stalls[4] >= 9` | **5** | Raised from provisional `3` (which upgraded 53.4% of Mode A T4 and inverted T4<T5) to `9`, yielding 14.7% Mode A / 7.3% 17-clue upgrades and a monotonic 105k projected tail (`T1 49.5% / T2 22.2% / T3 16.1% / T4 9.3% / T5 2.9%`). |
| **Tier 5** | Cutoff triggered | **5** | Unsolved after exhausting Tiers 1–4 (requires Forcing Chains / guessing). |

> **Why thresholds are cheap to tune later:** Because we store `base_tier` and `stalls[base_tier]` directly inside the `.sdkb` 9-byte payload (and full `stalls[2..4]` in the companion CSV), adjusting thresholds later requires a 1-second Python script—not a full C++ re-run.

---

## 4. Technique Catalogue & 32-Bit `technique_mask` Allocation

Bit indices (`0..31`) are the **frozen binary storage contract** for `technique_mask`. Execution order within each tier is governed by an explicit per-tier **`SCAN_ORDER` parity contract** (matched identically by Python and C++20):
- **Tier 1:** `FULL_HOUSE → NAKED_SINGLE → HIDDEN_SINGLE` (or `HIDDEN_SINGLE → NAKED_SINGLE` when `hidden_single_first = true`).
- **Tier 2:** `POINTING_PAIR_TRIPLE → BOX_LINE_REDUCTION → NAKED_PAIR → HIDDEN_PAIR → NAKED_TRIPLE → HIDDEN_TRIPLE`.
- **Tier 3:** `X_WING (13) → SKYSCRAPER (12) → TWO_STRING_KITE (14) → EMPTY_RECTANGLE (15) → XY_WING (17) → W_WING (16) → XYZ_WING (19) → SWORDFISH (18) → UNIQUE_RECTANGLE (9: Type 1 → Type 2 → Type 4) → NAKED_QUAD (10) → HIDDEN_QUAD (11)` *(human cognitive order; `UNIQUE_RECTANGLE` omitted when `allow_uniqueness = false`; optional bits `20..21` deferred post-MVP).*
- **Tier 4:** `X_CHAIN (22) → XY_CHAIN (23) → AIC (24) → ALS_XZ (25)` *(chain modes use shortest-chain-first branch-and-bound BFS minimizing odd link depth `1, 3, ..., <= max_aic_depth`, then smallest canonical start node `s`, then smallest end node `t >= s`; self-confirming odd cycles `t == s` emit `placements` in all three chain modes; `X_CHAIN`/`XY_CHAIN` traverse strictly digit-only / bivalue-peer edges respectively while non-self target eliminations intersect all board cells containing `d_s`; `AIC` eliminates `weak_all[s] ∩ weak_all[t]`; `ALS_XZ` enumerates disjoint ALSs of size `1..4` deduped and sorted by `(len(cells), cells)` and scans pairs in strict `for i in range(N): for j in range(i + 1, N)` order; optional bits `26..27` deferred post-MVP).*

| Tier | Bit | Technique Enum | Scan Order & Detection Notes | MVP Status |
| :--- | :---: | :--- | :--- | :--- |
| **1** | `0` | `FULL_HOUSE` | Any unit (row/col/box) with exactly 1 empty cell. | Required |
| **1** | `1` | `NAKED_SINGLE` | Any empty cell with `popcount(cands[c]) == 1`. | Required |
| **1** | `2` | `HIDDEN_SINGLE` | Any unit where digit `d` appears in only 1 cell. *(Configurable order with Naked Single via `profile` flag.)* | Required |
| **2** | `3` | `POINTING_PAIR_TRIPLE` | Digit `d` in a box is confined to 1 row or 1 col → eliminate `d` from rest of that line. | Required |
| **2** | `4` | `BOX_LINE_REDUCTION` | Digit `d` in a row/col is confined to 1 box → eliminate `d` from rest of that box. | Required |
| **2** | `5` | `NAKED_PAIR` | 2 cells in a unit whose candidate union has popcount 2. | Required |
| **2** | `6` | `HIDDEN_PAIR` | 2 digits in a unit confined to the exact same 2 cells (with extra candidates to strip). | Required |
| **2** | `7` | `NAKED_TRIPLE` | 3 cells in a unit whose candidate union has popcount 3. | Required |
| **2** | `8` | `HIDDEN_TRIPLE` | 3 digits in a unit confined to the exact same 3 cells. | Required |
| **3** | `9` | `UNIQUE_RECTANGLE` | UR Type 1, Type 2, and Type 4 (guarded by `allow_uniqueness = true`). | Required |
| **3** | `10` | `NAKED_QUAD` | 4 cells in a unit whose candidate union has popcount 4. | Required |
| **3** | `11` | `HIDDEN_QUAD` | 4 digits in a unit confined to the exact same 4 cells. | Required |
| **3** | `12` | `SKYSCRAPER` | Single-digit 2-row/2-col strong links sharing one aligned base; eliminate from peers of both roofs. | Required |
| **3** | `13` | `X_WING` | 2×2 basic fish (rows→cols and cols→rows). | Required |
| **3** | `14` | `TWO_STRING_KITE` | Single-digit row strong link + col strong link meeting in one box. | Required |
| **3** | `15` | `EMPTY_RECTANGLE` | Single-digit box ER pattern linked to a conjugate pair in a row/col. | Required |
| **3** | `16` | `W_WING` | Two identical bivalue cells `{a, b}` linked by a strong link on `a` (or `b`). | Required |
| **3** | `17` | `XY_WING` | Pivot `{x, y}` seeing wing1 `{x, z}` and wing2 `{y, z}` → eliminate `z` from common peers of wings. | Required |
| **3** | `18` | `SWORDFISH` | 3×3 basic fish (rows→cols and cols→rows). | Required |
| **3** | `19` | `XYZ_WING` | Pivot `{x, y, z}` seeing wing1 `{x, z}` and wing2 `{y, z}` → eliminate `z` from common peers of all 3. | Required |
| **3** | `20` | `FINNED_X_WING` | Optional Tier 3 extension (Finned/Sashimi 2×2 fish). | Optional |
| **3** | `21` | `JELLYFISH` | Optional Tier 3 extension (4×4 basic fish). | Optional |
| **4** | `22` | `X_CHAIN` | Unified BFS chain engine restricted to single-digit strong/weak links. | Required |
| **4** | `23` | `XY_CHAIN` | Unified BFS chain engine restricted to bivalue cells (`popcount == 2`). | Required |
| **4** | `24` | `AIC` | Full Alternating Inference Chain via unified strong/weak bipartite BFS (max depth configurable, e.g., 12). | Required |
| **4** | `25` | `ALS_XZ` | Almost Locked Sets XZ-Rule (singly & doubly linked; ALS size 1..4). | Required |
| **4** | `26` | `ALS_XY_WING` | Optional Tier 4 extension (3-ALS wing). | Optional |
| **4** | `27` | `SUE_DE_COQ` | Optional Tier 4 extension. | Optional |
| **5** | `28..30` | `RESERVED_FORCING` | Reserved for future Digit/Cell/Unit Forcing Chains. | Future |
| **5** | `31` | `TIER5_CUTOFF` | Set when Tiers 1–4 are exhausted without solving the board. | Required |

### Key Architectural Simplification for Tier 4: Unified Strong/Weak Link Graph

Do **not** write three separate search engines for `X-Chain`, `XY-Chain`, and `AIC`. Model candidate states as a bipartite graph of `(cell, digit, polarity ∈ {ON, OFF})` nodes:
- **Strong Link (`OFF → ON`):** Two candidates in the same cell (bivalue) OR two cells for the same digit in a unit (conjugate pair).
- **Weak Link (`ON → OFF`):** Any two distinct candidates in the same cell OR same digit in two peer cells.
- Run a **breadth-first search (BFS)** starting from `OFF` nodes to find alternating `Strong → Weak → Strong → ... → Strong` chains:
  - Restrict edges to a single digit `d` → **X-Chain**.
  - Restrict internal strong links to bivalue cells → **XY-Chain**.
  - Allow both cell and unit strong links → **AIC**.

---

## 5. Binary Protocol (`.sdkb`) & Data Structure Mapping

### 5.1 `.sdkb` 9-Byte Scorer Payload (Offset `32 + i * 60 + 51`)

| Field Name | Type | Bytes | MVP Semantics (Tier-Only Mode) | Future Detailed-Score Semantics |
| :--- | :--- | :---: | :--- | :--- |
| `difficulty_tier` | `uint8_t` | 1 | `final_tier` (`1..5`, after stall upgrade) | Dual-track final tier (`1..5`) |
| `max_step_score` | `uint16_t` | 2 | `base_tier` (`1..5`, raw highest tier triggered) | Highest single-step weight |
| `decayed_sum` | `uint16_t` | 2 | `stalls[base_tier]` (top-tier stall count) | Repetition-decayed sum |
| `technique_mask` | `uint32_t` | 4 | 32-bit mask of triggered technique families | Identical 32-bit mask |

### 5.2 Companion Analytics CSV Schema (Optional CLI Flag `--csv-out`)

For offline calibration and distribution analysis without altering `.sdkb` v1:
```csv
record_idx,minlex_hash,clues,is_minimal,base_tier,final_tier,stalls_t2,stalls_t3,stalls_t4,total_steps,fill_steps,elim_steps,cands_removed,technique_mask_hex,elapsed_us
```
- `fill_steps`: number of Tier 1 placement steps.
- `elim_steps`: number of Tier 2–4 elimination/pattern steps (`== stalls_t2 + stalls_t3 + stalls_t4`).
- `total_steps`: `fill_steps + elim_steps`.
- `cands_removed`: candidates removed by Tier 2–4 eliminations only (excludes peer clearing after digit placements).
- `elapsed_us`: wall-clock scoring time in microseconds (excluded from determinism/parity checks).

For the frozen C++20 parity contract (`golden/golden_2000_expected.csv`), `elapsed_us` is omitted to produce a deterministic 14-column LF-only CSV:
```csv
record_idx,minlex_hash,clues,is_minimal,base_tier,final_tier,stalls_t2,stalls_t3,stalls_t4,total_steps,fill_steps,elim_steps,cands_removed,technique_mask_hex
```
Cross-platform SHA-256 consistency is enforced via root `.gitattributes` (`golden/*.csv` and `golden/*.json` as `text eol=lf`; `golden/*.sdkb` as `binary`).

### 5.3 Core In-Memory Data Structures

- **`Board` / `BitBoard` (250 bytes in C++, stack-copyable):**
  - `uint8_t values[81]` (`0` = empty, `1..9` = digit)
  - `uint16_t cands[81]` (low 9 bits: bit `d-1` = candidate `d` available)
  - `uint8_t empty_cells`
- **`Step`:**
  - `TechniqueId tech`
  - `uint8_t tier`
  - `placements` (small fixed-capacity vector in C++, list in Python)
  - `eliminations` (small fixed-capacity vector in C++, list in Python)
- **`ScorerConfig`:**
  - `bool allow_uniqueness = true`
  - `bool hidden_single_first = false` (default: Naked Single before Hidden Single)
  - `uint8_t max_aic_depth = 12`
  - `uint16_t upgrade_thresh[6] = {0, 0, 8, 5, 9, 0}`
  - `bool debug_verify_with_oracle = false`

---

## 6. Repository Layout (Dual-Language Structure)

```text
sudoku-tier-scorer/
├── .gitattributes                 # Pins golden/ CSV/JSON to LF and .sdkb to binary
├── README.md                      # Project overview, quickstart & CLI usage
├── docs/
│   ├── Design.md                  # This design & implementation plan
│   └── SDKB_FORMAT.md             # Frozen .sdkb v1 binary contract
├── golden/                        # Frozen Stage A -> Stage B parity contract
│   ├── golden_2000.sdkb           # 2,000 dedup_mode=0 unscored puzzles (120,032 B)
│   ├── golden_2000_expected.csv   # 14-column deterministic LF expected outputs
│   └── golden_2000.meta.json      # Frozen ScorerConfig, SHA-256 digests & counts
├── data/                          # Git-ignored local .sdkb shards for testing
├── out/                           # Git-ignored scored outputs & CSV reports
├── python/                        # Stage A: Python prototype & calibration suite
│   ├── pyproject.toml             # pytest configuration
│   ├── requirements-dev.txt       # Dev dependencies (pytest)
│   ├── defs.py                    # Tech enum, Step, ScorerConfig, ScoreResult
│   ├── sdkb_io.py                 # .sdkb binary reader/writer + 81-char .txt loader
│   ├── tables.py                  # Precomputed units (27), peers (20/cell), intersections
│   ├── board.py                   # Bitmask Board (int 9-bit cands) + Backtracking Oracle
│   ├── techniques/
│   │   ├── tier1.py               # Full House, Naked/Hidden Single
│   │   ├── tier2.py               # Pointing, Box/Line, Naked/Hidden Pair & Triple
│   │   ├── tier3.py               # UR 1/2/4, Quads, Fish, Short Chains, Wings
│   │   └── tier4.py               # Unified Strong/Weak Graph BFS (X/XY/AIC) + ALS-XZ
│   ├── scorer.py                  # Greedy Reset Loop, stall bucketing, upgrade rule
│   ├── calibrate.py               # Phase 4: sample-run, analyze & freeze-golden
│   ├── cli.py                     # CLI: info, selfcheck, score (.txt/.sdkb) & CSV export
│   └── tests/
│       ├── test_tables.py         # Topology table invariants
│       ├── test_board.py          # Board ops & MRV oracle tests
│       ├── test_sdkb_io.py        # .sdkb v1 test vectors & round-trip tests
│       ├── test_techniques.py     # Unit tests per technique
│       ├── test_scorer.py         # Greedy loop, upgrade rules & determinism tests
│       ├── test_golden_parity.py  # golden_2000 integrity, SHA-256 & full parity tests
│       └── test_oracle_fuzz.py    # Oracle verification on real shards (zero false elims)
├── cpp/                           # Stage B: High-performance C++20 production engine
│   ├── CMakeLists.txt
│   ├── include/
│   │   ├── core/                  # Reused/ported tables.hpp, board.hpp, solver.hpp
│   │   ├── storage/sdkb.hpp       # Zero-copy / buffered .sdkb reader & 9-byte writer
│   │   └── scorer/
│   │       ├── types.hpp          # TechniqueId, BitMask, Step, ScoreResult, ScorerConfig
│   │       ├── tier1.hpp          # Fast path
│   │       ├── tier2.hpp          # Single-unit eliminations
│   │       ├── tier3.hpp          # Cross-unit fixed patterns
│   │       ├── tier4.hpp          # Unified BFS chains + ALS-XZ
│   │       └── engine.hpp         # Main Greedy Reset Loop & thread-pool shard runner
│   ├── src/
│   │   ├── main.cpp               # CLI: score, verify-parity, stats
│   │   └── ...                    # .cpp implementations
│   └── tests/
│       └── test_parity.cpp        # Bit-exact parity test against Python golden JSON/CSV
└── colab/
    └── run_colab_scoring.ipynb    # Drive mount, C++ build, sharded resume runner, stats
```

---

## 7. Detailed Phased Construction Plan (施工计划)

### Phase 0: Python Foundation, `.sdkb` I/O & Solution Oracle
**Objective:** Stand up the Python workspace, `.sdkb` reader/writer, topology tables, and backtracking oracle.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P0.1** | `python/tables.py` | Precompute `ROWS[9]`, `COLS[9]`, `BOXES[9]`, `UNITS[27]`, `PEERS[81]` (20 peers each), `CELL_UNITS[81]`, and `BOX_LINE_INTERSECTIONS`. |
| **P0.2** | `python/board.py` | Implement `Board` using 9-bit integer bitmasks (`cands[81]`), `place(cell, digit)`, `eliminate(cell, digit)`, and fast MRV backtracking `solve_unique(grid)` returning the unique 81-digit solution `S`. |
| **P0.3** | `python/sdkb_io.py` | Parse 32-byte `.sdkb` header and 60-byte `PuzzleRecord` (unpack 41-byte 4-bit nibbles into 81 ints); support reading plain 81-char `.txt` files and writing back only bytes `51..59`. |

**Exit Criteria:**
- Successfully load a real `.sdkb` shard from `sudoku-generator`, unpack 100 random puzzles, solve all 100 uniquely, and confirm round-trip `.sdkb` read/write leaves bytes `0..50` bit-for-bit identical.

---

### Phase 1: Python Tier 1 (Fast Path), Tier 2 & Main Greedy Loop
**Objective:** Complete the scoring loop skeleton and all Tier 1 & Tier 2 techniques.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P1.1** | `python/techniques/tier1.py` | Implement `find_full_house`, `find_naked_single`, `find_hidden_single`. |
| **P1.2** | `python/techniques/tier2.py` | Implement `find_pointing`, `find_box_line`, `find_naked_subset(k=2,3)` (single-unit scope), `find_hidden_subset(k=2,3)` scanned in canonical order (`Pointing → Box/Line → NP → HP → NT → HT`). |
| **P1.3** | `python/scorer.py` | Implement the Greedy Reset Loop, `stalls[6]` bucketing, `technique_mask` bit setting, Tier 5 cutoff fallback, and Debug Oracle assertion hook. |
| **P1.4** | `python/tests/test_techniques.py` | Add unit tests for every Tier 1 & Tier 2 technique using minimal crafted board states. |

**Exit Criteria:**
- Run on 500 mixed puzzles (Mode B + Mode A) with `debug_verify_with_oracle=True`: **0 assertion failures** (zero wrong placements, zero false eliminations).
- All Mode B (32–36 clue Easy) puzzles classify predominantly as Tier 1 or low-stall Tier 2.

---

### Phase 2: Python Tier 3 Fixed Cross-Unit Patterns
**Objective:** Implement all required Tier 3 techniques so medium-hard puzzles do not falsely escalate to Tier 4.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P2.1** | Fish & Subsets | Implement `find_naked_subset(k=4)`, `find_hidden_subset(k=4)`, `find_x_wing`, `find_swordfish`. |
| **P2.2** | Single-Digit Short Chains | Implement `find_skyscraper`, `find_two_string_kite`, `find_empty_rectangle`. |
| **P2.3** | Wings | Implement `find_w_wing`, `find_xy_wing`, `find_xyz_wing`. |
| **P2.4** | Uniqueness | Implement `find_unique_rectangle` (Type 1, Type 2, Type 4) gated by `config.allow_uniqueness`. |
| **P2.5** | Unit + Fuzz Validation | Add dedicated textbook test cases for each Tier 3 technique and run oracle fuzzing on 2,000 Mode A + Royle 17 puzzles. |

**Exit Criteria:**
- **0 oracle assertion failures** across 2,000 puzzles.
- Verify that every Tier 3 bit (`9..19`) is exercised on the test corpus (confirming no dead/unreachable detectors).

---

### Phase 3: Python Tier 4 (Unified Chain BFS & ALS-XZ) + Tier 5 Cutoff
**Objective:** Complete the MVP logic engine with dynamic chains and ALS-XZ.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P3.1** | Lazy Graph Builder | Implement `build_link_graph(board)` returning strong-link and weak-link adjacency lists over `(cell, digit)` nodes. |
| **P3.2** | Unified Chain BFS | Implement `find_chain(graph, mode)` supporting `X_CHAIN` (single digit), `XY_CHAIN` (bivalue cells), and `AIC` (general strong/weak alternation, max depth 12). Eliminate targets seeing both chain endpoints. |
| **P3.3** | ALS-XZ Detector | Enumerate ALS of size `1..4` per unit; match pairs `(ALS_A, ALS_B)` sharing 1 or 2 Restricted Common Candidates (RCC `X`) and a common target `Z`; support both singly-linked and doubly-linked eliminations. |
| **P3.4** | Tier 5 Cutoff | When Tiers 1–4 all return `None`, set `base_tier = 5`, `stalls[5] = 1`, `mask |= (1 << 31)`, and terminate cleanly. |

**Exit Criteria:**
- **0 oracle assertion failures** across 3,000 stratified puzzles (including hard 17-clue puzzles).
- Inspect trace logs on 20 sample Tier 4 puzzles to verify human-readable validity of discovered chains and ALS-XZ steps.

---

### Phase 4: Python Validation, Threshold Tuning & Golden Dataset Freeze
**Objective:** Validate tier distribution, tune provisional upgrade thresholds, and freeze a golden test dataset before writing C++.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P4.1** | Stratified Sample Run | Score 3,000–5,000 stratified puzzles (Mode B + Mode A + Royle 17) in Python and export companion CSV. |
| **P4.2** | Distribution & Threshold Check | Plot histograms of `base_tier`, `stalls[2]`, `stalls[3]`, `stalls[4]`, and `final_tier`. Adjust provisional thresholds `(8, 5, 3)` if any tier is severely over- or under-populated. |
| **P4.3** | Golden Parity Dataset | Export `golden_2000.sdkb` + `golden_2000_expected.csv` containing exact `base_tier`, `final_tier`, `stalls[2..4]`, `elim_steps`, and `technique_mask` for every puzzle. |

**Exit Criteria:**
- Deterministic, reproducible Python output (two consecutive runs produce identical hashes).
- `golden_2000_expected.csv` committed as the C++ porting contract.

---

### Phase 5: C++20 Port — Core, `.sdkb` I/O, Tiers 1–3
**Objective:** Port the validated Python engine to high-performance C++20 with zero heap allocations in the hot path.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P5.1** | Core & Storage | Reuse `tables.hpp`, `board.hpp`, `solver.hpp` from `sudoku-generator`; implement `storage/sdkb.hpp` for buffered reading and 9-byte payload writeback. |
| **P5.2** | Tiers 1–3 Port | Port Tier 1, Tier 2, and Tier 3 detectors using `<bit>` (`std::popcount`, `std::countr_zero`) and fixed-size stack arrays (`std::array`). Match Python's exact iteration order (cell `0..80`, unit `0..26`, digit `1..9`) to guarantee deterministic parity. |
| **P5.3** | Debug Oracle in C++ | Add `#ifdef SCORER_DEBUG_ORACLE` / `--verify-oracle` flag invoking `solver.hpp` on every step. |

**Exit Criteria:**
- Clean C++20 build with `-O3 -Wall -Wextra`.
- **100% bit-exact parity** with Python on all Tier 1–3 puzzles in `golden_2000.sdkb`.

---

### Phase 6: C++20 Port — Tier 4, Multithreading & Full Parity Gate
**Objective:** Port Tier 4 (Unified Chain BFS + ALS-XZ), add multi-threaded shard processing, and pass the 100% parity gate.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P6.1** | Tier 4 Port | Port `build_link_graph`, unified BFS (`X-Chain`, `XY-Chain`, `AIC`), and `ALS-XZ` using flat pre-allocated thread-local buffers (no per-puzzle `std::vector` churn). |
| **P6.2** | Multi-Threaded Runner | Implement `std::thread` worker pool partitioning records across CPU cores (`std::thread::hardware_concurrency()`), writing results into a pre-allocated output buffer and flushing once per shard. |
| **P6.3** | Full Parity Test | Run `test_parity` comparing C++20 output against `golden_2000_expected.csv`. |

**Exit Criteria:**
- **100% exact match** on `final_tier`, `base_tier`, `stalls[2..4]`, and `technique_mask` across all 2,000 golden puzzles (and 0 oracle assertion failures).
- Local benchmark achieves **< 1 ms/puzzle average** on mixed corpus (expected ~50–300 µs/puzzle for Tiers 1–3).

---

### Phase 7: Google Colab High-RAM CPU Deployment & Full-Bank Scoring
**Objective:** Score the entire 105,000+ `.sdkb` puzzle bank on Google Colab safely with checkpointing and verify results locally.

| Task ID | Deliverable | Concrete Implementation Details |
| :--- | :--- | :--- |
| **P7.1** | Colab Notebook | Create `colab/run_colab_scoring.ipynb` mounting Google Drive, compiling C++ with `g++ -O3 -march=native -std=c++20 -pthread`, and looping over `.sdkb` shards. |
| **P7.2** | Shard Checkpointing | Write each scored shard to `scored/<shard_name>.sdkb` (plus `scored/<shard_name>.csv`) atomically via temp file + rename. On session reconnect, skip shards already present in `scored/`. |
| **P7.3** | Post-Run Verification | Pull scored `.sdkb` shards back locally and run `sudoku_factory stats` and `sudoku_factory verify --sample 2000` to confirm zero corruption and inspect final 5-tier histograms. |

**Colab Operational Rules:**
- **Runtime:** Select **High-RAM CPU** (~8 vCPU, ~0.1–0.5 CU/hr). **Never enable GPU** (zero speedup for branch-heavy logic, 10x–30x higher CU burn).
- **Expected Cost:** Scoring 105,000 mixed puzzles with Tier 5 cutoff enabled is estimated at **< 5 minutes (< 0.1 CU)**.

---

## 8. Risk Register & Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Subtle false elimination in Tier 3/4 detectors** | Silently corrupts puzzle state or misclassifies tier. | Mandatory Solution Oracle assertion in Python fuzzing and C++ debug builds on every step. |
| **Python vs. C++ tie-breaking divergence** | Different scan order triggers different technique first, breaking parity. | Lock canonical loop order (`unit 0..26`, `cell 0..80`, `digit 1..9`) in both languages and gate on `golden_2000_expected.csv`. |
| **Tier 4 ALS / AIC combinatorial slowdown on edge cases** | Single pathological puzzle stalls a worker thread. | Cap ALS size at `<= 4`, cap AIC BFS depth at `12`, and apply Tier 5 cutoff immediately on exhaustion. |
| **Colab runtime disconnection mid-batch** | Loss of in-memory progress. | Process per-shard (10k–20k puzzles/shard), flush directly to Google Drive, and skip completed shards on resume. |
| **Provisional upgrade thresholds skew tier distribution** | Too many or too few puzzles in Tier 3/4/5. | Store `base_tier` and `stalls[base_tier]` in `.sdkb` + full per-tier stalls in CSV so thresholds can be re-evaluated offline in seconds. |

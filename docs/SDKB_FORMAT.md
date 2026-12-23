# `.sdkb` Binary Format Specification (v1 — Frozen)

This document is the **self-contained, language-agnostic contract** for the `.sdkb` v1 binary puzzle bank format produced by `sudoku-generator`. Any external scorer, validator, or packaging tool (C++, Rust, Python, Go, etc.) can read, validate, and populate the 9 scoring bytes in `.sdkb` shards using only this specification—no shared source code is required.

---

## 1. Format Overview & Ownership Boundary

- **Endianness:** All multi-byte integers are **little-endian** (LE).
- **Layout:** A flat binary file with no alignment padding and no trailing footer:
  ```text
  [ 32-byte SDKB Header ] [ 60-byte PuzzleRecord #0 ] [ 60-byte PuzzleRecord #1 ] ... [ 60-byte PuzzleRecord #(N-1) ]
  ```
- **Total File Size:** `32 + 60 * record_count` bytes.
- **Record Offset Formula:** Record `i` (`0 <= i < record_count`) begins at byte offset `32 + i * 60`.
  - Its 9 scorer-owned bytes sit at file offsets `[32 + i * 60 + 51 .. 32 + i * 60 + 59]`.
- **Ownership Split:**
  - **Generator-owned (immutable after generation):** The entire 32-byte header and bytes `[0..50]` of every `PuzzleRecord`. External scorers **must not** modify these bytes.
  - **Scorer-owned (mutable by external scorer):** Bytes `[51..59]` of every `PuzzleRecord`. `sudoku-generator` zero-initializes them (`0x00`); the external scorer populates them. `sudoku_factory verify` accepts non-zero values in `[51..59]`.

---

## 2. 32-Byte `SDKB` Header Layout

| Byte Offset | Size | Type | Field | Description / Contract |
| :--- | :---: | :--- | :--- | :--- |
| `0..3` | 4 | `char[4]` | `magic` | ASCII `'S'`, `'D'`, `'K'`, `'B'` (hex: `53 44 4B 42`) |
| `4..5` | 2 | `uint16` LE | `version` | Format version. Must be `1` (`01 00`) |
| `6` | 1 | `uint8` | `dedup_mode` | `0` = `Solution`, `1` = `Puzzle`. Any other value is invalid |
| `7` | 1 | `uint8` | `flags` | Bit `0` (`0x01`) = `kFlagCanonicalStored` (always set by `sudoku-generator`). Bits `1..7` reserved (`0`) |
| `8..15` | 8 | `uint64` LE | `record_count` | Exact number of 60-byte `PuzzleRecord` entries in this file (`0` is valid) |
| `16..31` | 16 | `uint8[16]` | `reserved` | Zero-filled (`0x00` × 16) on write; v1 readers must ignore on read |

---

## 3. 60-Byte `PuzzleRecord` Layout

| Byte Offset | Size | Type | Field | Owner | Description / Contract |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `0..40` | 41 | `uint8[41]` | `packed_puzzle` | Generator | 81-cell puzzle packed as 4-bit nibbles (see §4) |
| `41..48` | 8 | `uint64` LE | `minlex_hash` | Generator | `XXH64(canonical_81_bytes, len=81, seed=0)` (see §5) |
| `49` | 1 | `uint8` | `clues` | Generator | Count of non-zero cells in `packed_puzzle` (`17..81` for valid puzzles) |
| `50` | 1 | `uint8` | `is_minimal` | Generator | `1` = verified strictly minimal; `0` = early-stop / non-minimal. Values `> 1` are invalid |
| `51` | 1 | `uint8` | `difficulty_tier` | Scorer | `0` = unscored; `1..5` = Easy / Medium / Hard / Unfair / Extreme (`sudoku_factory stats` accepts `0..255`) |
| `52..53` | 2 | `uint16` LE | `max_step_score` | Scorer | Bottleneck single-step technique score (`0` when unscored) |
| `54..55` | 2 | `uint16` LE | `decayed_sum` | Scorer | Cumulative workload score with repetition decay (`0` when unscored) |
| `56..59` | 4 | `uint32` LE | `technique_mask` | Scorer | Bitmask of triggered solving techniques (`0` when unscored) |

---

## 4. 4-Bit Nibble Packing Rules

Cells are indexed row-major: `i = row * 9 + col` (`0 <= i <= 80`, `0 <= row, col <= 8`). Each cell value is `0` (empty) or `1..9` (digit). Values `10..15` are invalid.

- **Pairs `k = 0..39` (cells `0..79`):**
  - Low nibble (bits `0..3`) holds the **even** cell `2*k`.
  - High nibble (bits `4..7`) holds the **odd** cell `2*k + 1`.
  - `packed_puzzle[k] = (cell[2*k] & 0x0F) | ((cell[2*k + 1] & 0x0F) << 4)`
- **Final byte `k = 40` (cell `80`):**
  - Low nibble (bits `0..3`) holds cell `80`.
  - **High-nibble-zero invariant:** `(packed_puzzle[40] & 0xF0) == 0` is mandatory.
  - `packed_puzzle[40] = cell[80] & 0x0F`

---

## 5. Canonicalization, Hashing & Client Randomization

### 5.1 Sudoku Symmetry Group & `Transform` Order
Canonicalization acts over the full Sudoku symmetry group of order `2 × 6^8 × 9! = 1,218,998,108,160`. Every `Transform` applies three operations in this **fixed order**:

1. **Transpose (optional):** If `transpose`, `g1(r, c) = g(c, r)`; otherwise `g1(r, c) = g(r, c)`.
2. **Band/stack-preserving pull permutation:** `g2(r, c) = g1(row_map[r], col_map[c])`, where `row_map` maps each band `{0..2}`, `{3..5}`, `{6..8}` onto a single band, and `col_map` maps each stack `{0..2}`, `{3..5}`, `{6..8}` onto a single stack.
3. **Digit relabeling:** `out(r, c) = relabel[g2(r, c)]`, where `relabel` is a bijection on `{1..9}` with `relabel[0] = 0`.

### 5.2 Minlex Canonical Form
Given a grid or partial puzzle `g` (81 bytes in `{0..9}`):
- Compare candidate transforms **row-major** across all 81 cells.
- **Empty cells (`0`) sort strictly before digits `1..9`** (`0 < 1 < 2 < ... < 9`).
- After each geometric transform, relabel digits `1..9` in **order of first appearance** when scanning row-major from cell `0` to cell `80`.
- `minlex(g)` is the unique lexicographically minimum result over all `2 × 6^8 = 3,359,232` geometric transforms.

### 5.3 `XXH64` Fingerprinting
- Algorithm: **XXH64** (xxHash v0.8.2 standard specification) with **seed = `0`**.
- **Critical Input Convention:** Hash the **81 raw byte values `{0x00 .. 0x09}`** directly—**NOT** ASCII characters `'0'..'9'` or `'.'`.
- Stored on disk as `uint64` little-endian at record offset `41..48`.

### 5.4 `DedupMode` Semantics
- **`DedupMode::Solution` (`dedup_mode = 0`):**
  1. Solve the puzzle for its unique solution `S`.
  2. Compute `(canon_S, t) = minlex_with_transform(S)` such that `apply(t, S) == canon_S`.
  3. Store `apply(t, puzzle)` in `packed_puzzle` and `XXH64(canon_S, seed=0)` in `minlex_hash`.
  4. **Automorphism verification rule:** A solved grid `S` may have non-trivial automorphisms, so verifiers must check `minlex(S) == S` and `XXH64(S, 0) == minlex_hash`—do **not** require `apply(minlex_with_transform(S).t, puzzle) == puzzle`.
- **`DedupMode::Puzzle` (`dedup_mode = 1`):**
  1. Compute `canon_P = minlex(puzzle)`.
  2. Store `canon_P` in `packed_puzzle` and `XXH64(canon_P, seed=0)` in `minlex_hash`.

### 5.5 Play-Time Client Randomization
> [!IMPORTANT]
> Because `.sdkb` records are stored in canonical orientation (for example, row 0 of every solved grid in `Solution` mode is always `123456789`), **game clients must apply a uniform random Sudoku `Transform` before displaying a puzzle to players**.

---

## 6. Sharding & Integrity Validation Rules

### 6.1 Sharding Naming Convention
- **Single-file output (`--shard-size 0`):** `<output_path>` verbatim.
- **Sharded output (`--shard-size > 0`):** `<parent>/<stem>_<NNN><ext>`, where `<NNN>` is zero-padded to at least 3 digits (`000`, `001`, ..., `999`, `1000`, ...) and `<ext>` defaults to `.sdkb` if omitted.
- **Resume numbering:** When resuming into an existing directory, `sudoku-generator` scans matching `<stem>_<digits><ext>` files and starts at `max_index + 1`.
- **Multi-shard consistency:** All shards belonging to the same bank must share the same `dedup_mode`. Recommended shard size for local-to-cloud parallel scoring is `10000` or `20000` records (~0.57–1.14 MiB per shard).

### 6.2 Integrity Validation Checklist
Before reading or mutating a `.sdkb` file, consumers should validate:
1. `file_size >= 32`.
2. `magic == b"SDKB"`, `version == 1`, and `dedup_mode in (0, 1)`.
3. `(file_size - 32) % 60 == 0`.
4. `(file_size - 32) // 60 == record_count`. (An empty file with `record_count == 0` and `file_size == 32` is valid.)
5. Per record:
   - `(packed_puzzle[40] & 0xF0) == 0`.
   - Every unpacked cell value satisfies `0 <= cell <= 9`.
   - `sum(1 for c in cells if c != 0) == clues`.
   - `is_minimal in (0, 1)`.
   - `minlex_hash` is unique across all records in the bank.

---

## 7. Reference Pseudocode (Python 3)

```python
import os
import struct

HEADER_FMT = "<4sHBB Q 16s"   # 32 bytes
RECORD_FMT = "<41s Q BB B H H I"  # 60 bytes
HEADER_SIZE = 32
RECORD_SIZE = 60

def unpack_grid81(packed41: bytes) -> list[int]:
    if len(packed41) != 41:
        raise ValueError("packed_puzzle must be 41 bytes")
    if packed41[40] & 0xF0:
        raise ValueError("packed_puzzle[40] high nibble must be 0")
    cells = [0] * 81
    for k in range(40):
        b = packed41[k]
        cells[2 * k] = b & 0x0F
        cells[2 * k + 1] = (b >> 4) & 0x0F
    cells[80] = packed41[40] & 0x0F
    return cells

def pack_grid81(cells: list[int]) -> bytes:
    if len(cells) != 81 or any(not (0 <= v <= 9) for v in cells):
        raise ValueError("cells must have 81 values in 0..9")
    out = bytearray(41)
    for k in range(40):
        out[k] = (cells[2 * k] & 0x0F) | ((cells[2 * k + 1] & 0x0F) << 4)
    out[40] = cells[80] & 0x0F
    return bytes(out)

def score_and_update_shard_atomic(in_path: str, out_path: str, score_fn) -> None:
    file_size = os.path.getsize(in_path)
    if file_size < HEADER_SIZE or (file_size - HEADER_SIZE) % RECORD_SIZE != 0:
        raise ValueError(f"Corrupt .sdkb file size: {file_size}")

    tmp_path = out_path + ".tmp"
    with open(in_path, "rb") as fin, open(tmp_path, "wb") as fout:
        hdr_bytes = fin.read(HEADER_SIZE)
        magic, version, dedup_mode, flags, record_count, _reserved = struct.unpack(HEADER_FMT, hdr_bytes)
        if magic != b"SDKB" or version != 1 or dedup_mode not in (0, 1):
            raise ValueError("Invalid or unsupported SDKB header")
        if (file_size - HEADER_SIZE) // RECORD_SIZE != record_count:
            raise ValueError("Header record_count does not match file size")

        fout.write(hdr_bytes)  # preserve header verbatim
        for _ in range(record_count):
            rec = bytearray(fin.read(RECORD_SIZE))
            packed, minlex_hash, clues, is_minimal, *_ = struct.unpack(RECORD_FMT, rec)
            cells = unpack_grid81(packed)

            # score_fn returns (difficulty_tier: u8, max_step_score: u16, decayed_sum: u16, technique_mask: u32)
            tier, max_step, decayed_sum, tech_mask = score_fn(cells)

            # Overwrite ONLY scorer-owned bytes [51..59]
            struct.pack_into("<BHHI", rec, 51, tier, max_step, decayed_sum, tech_mask)
            fout.write(rec)

    os.replace(tmp_path, out_path)
```

*(For in-place updates on an existing shard, seek directly to `32 + i * 60 + 51` and write `struct.pack("<BHHI", tier, max_step, decayed_sum, tech_mask)`—9 bytes.)*

---

## 8. Verified Test Vector (Arto Inkala 2012)

External implementations can verify exact packing, endianness, canonicalization, and `XXH64` parity against this machine-verified vector (produced directly by `sudoku_factory import` and `sudoku_tool`):

- **Input Puzzle (21 clues, strictly minimal):**
  `800000000003600000070090200050007000000045700000100030001000068008500010090000400`
- **Unique Solution (canonical Minlex):**
  `123456789457189236698723415285914367761532948934867152346278591579641823812395674`
- **Solution `XXH64(raw_bytes, seed=0)`:** `0xe59f8f187eced18b`
- **Puzzle Canonical Minlex:**
  `........1.....2.3...4.5.6.....6..7....678.....3...9.....8...5...9...7.1.12.....9.`
- **Puzzle `XXH64(raw_bytes, seed=0)`:** `0xd273a7b6ee0d92da`

### `DedupMode::Solution` (`dedup_mode = 0`, 92 bytes total)
- **Header (`[0..31]`):**
  ```text
  53 44 4B 42 01 00 00 01 01 00 00 00 00 00 00 00
  00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
  ```
- **Record (`[0..59]`):**
  ```text
  [00..40] 01 00 00 07 00 05 00 09 00 90 08 00 00 05 00 10
           30 06 00 00 20 00 98 00 60 10 00 03 00 70 00 00
           00 06 00 00 00 02 50 00 04
  [41..48] 8B D1 CE 7E 18 8F 9F E5   (0xe59f8f187eced18b LE)
  [49..50] 15 01                     (clues=21, is_minimal=1)
  [51..59] 00 00 00 00 00 00 00 00 00 (unscored)
  ```

### `DedupMode::Puzzle` (`dedup_mode = 1`, 92 bytes total)
- **Header (`[0..31]`):**
  ```text
  53 44 4B 42 01 00 01 01 01 00 00 00 00 00 00 00
  00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
  ```
- **Record (`[0..59]`):**
  ```text
  [00..40] 00 00 00 00 01 00 00 02 03 00 04 05 06 00 00 06
           70 00 00 76 08 00 00 03 00 09 00 00 08 00 05 00
           09 00 07 01 21 00 00 90 00
  [41..48] DA 92 0D EE B6 A7 73 D2   (0xd273a7b6ee0d92da LE)
  [49..50] 15 01                     (clues=21, is_minimal=1)
  [51..59] 00 00 00 00 00 00 00 00 00 (unscored)
  ```

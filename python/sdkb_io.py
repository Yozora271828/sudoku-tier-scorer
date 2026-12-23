""".sdkb v1 reader/writer (docs/SDKB_FORMAT.md) and plain-text puzzle loader.

Ownership rule: the 32-byte header and record bytes 0..50 are generator-owned and
are never modified here. Only the 9 scorer bytes 51..59 are written.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import BinaryIO, Callable, Iterator, Mapping, Sequence

HEADER_FMT = "<4sHBBQ16s"
RECORD_FMT = "<41sQBBBHHI"
PAYLOAD_FMT = "<BHHI"
HEADER_SIZE = 32
RECORD_SIZE = 60
PAYLOAD_OFFSET = 51
PAYLOAD_SIZE = 9
MAGIC = b"SDKB"

assert struct.calcsize(HEADER_FMT) == HEADER_SIZE
assert struct.calcsize(RECORD_FMT) == RECORD_SIZE
assert struct.calcsize(PAYLOAD_FMT) == PAYLOAD_SIZE

Payload = tuple[int, int, int, int]  # (difficulty_tier u8, max_step_score u16, decayed_sum u16, technique_mask u32)
ZERO_PAYLOAD: Payload = (0, 0, 0, 0)


class SdkbError(ValueError):
    """Malformed or unsupported .sdkb data."""


# ---------------------------------------------------------------- nibbles
def unpack_grid81(packed41: bytes) -> list[int]:
    if len(packed41) != 41:
        raise SdkbError("packed_puzzle must be 41 bytes")
    if packed41[40] & 0xF0:
        raise SdkbError("packed_puzzle[40] high nibble must be 0")
    cells = [0] * 81
    for k in range(40):
        b = packed41[k]
        cells[2 * k] = b & 0x0F
        cells[2 * k + 1] = (b >> 4) & 0x0F
    cells[80] = packed41[40] & 0x0F
    return cells


def pack_grid81(cells: Sequence[int]) -> bytes:
    if len(cells) != 81 or any(not (0 <= v <= 9) for v in cells):
        raise SdkbError("cells must have 81 values in 0..9")
    out = bytearray(41)
    for k in range(40):
        out[k] = (cells[2 * k] & 0x0F) | ((cells[2 * k + 1] & 0x0F) << 4)
    out[40] = cells[80] & 0x0F
    return bytes(out)


def pack_payload(payload: Payload) -> bytes:
    tier, max_step, decayed, mask = payload
    if not (0 <= tier <= 0xFF and 0 <= max_step <= 0xFFFF and 0 <= decayed <= 0xFFFF and 0 <= mask <= 0xFFFFFFFF):
        raise SdkbError(f"payload out of range: {payload}")
    return struct.pack(PAYLOAD_FMT, tier, max_step, decayed, mask)


# ---------------------------------------------------------------- structures
@dataclass(frozen=True)
class SdkbHeader:
    version: int
    dedup_mode: int
    flags: int
    record_count: int
    raw: bytes

    @classmethod
    def build(cls, record_count: int, dedup_mode: int = 0, flags: int = 1) -> "SdkbHeader":
        raw = struct.pack(HEADER_FMT, MAGIC, 1, dedup_mode, flags, record_count, bytes(16))
        return cls(1, dedup_mode, flags, record_count, raw)


@dataclass(frozen=True)
class PuzzleRecord:
    index: int
    cells: tuple[int, ...]
    minlex_hash: int
    clues: int
    is_minimal: int
    payload: Payload
    raw: bytes

    @property
    def is_mode_b(self) -> bool:
        """Mode B (early-stop easy) heuristic from Design.md §2.4."""
        return self.is_minimal == 0 and 32 <= self.clues <= 36

    @staticmethod
    def build_raw(cells: Sequence[int], minlex_hash: int, is_minimal: int, payload: Payload = ZERO_PAYLOAD) -> bytes:
        clues = sum(1 for c in cells if c)
        return pack_grid81(cells) + struct.pack("<QBB", minlex_hash, clues, is_minimal) + pack_payload(payload)


def parse_header(hdr: bytes) -> SdkbHeader:
    if len(hdr) != HEADER_SIZE:
        raise SdkbError(f"header must be {HEADER_SIZE} bytes, got {len(hdr)}")
    magic, version, dedup_mode, flags, record_count, _reserved = struct.unpack(HEADER_FMT, hdr)
    if magic != MAGIC:
        raise SdkbError(f"bad magic {magic!r}")
    if version != 1:
        raise SdkbError(f"unsupported version {version}")
    if dedup_mode not in (0, 1):
        raise SdkbError(f"invalid dedup_mode {dedup_mode}")
    return SdkbHeader(version, dedup_mode, flags, record_count, bytes(hdr))


def parse_record(index: int, rec: bytes) -> PuzzleRecord:
    if len(rec) != RECORD_SIZE:
        raise SdkbError(f"record {index}: expected {RECORD_SIZE} bytes, got {len(rec)}")
    packed, minlex_hash, clues, is_minimal, tier, max_step, decayed, mask = struct.unpack(RECORD_FMT, rec)
    cells = unpack_grid81(packed)
    if any(v > 9 for v in cells):
        raise SdkbError(f"record {index}: cell value > 9")
    return PuzzleRecord(index, tuple(cells), minlex_hash, clues, is_minimal, (tier, max_step, decayed, mask), bytes(rec))


def read_header(f: BinaryIO, file_size: int) -> SdkbHeader:
    """Read and validate the header against the file size (§6.2 checks 1-4)."""
    if file_size < HEADER_SIZE:
        raise SdkbError(f"file too small: {file_size} bytes")
    hdr = parse_header(f.read(HEADER_SIZE))
    if (file_size - HEADER_SIZE) % RECORD_SIZE != 0:
        raise SdkbError(f"corrupt file size {file_size}")
    if (file_size - HEADER_SIZE) // RECORD_SIZE != hdr.record_count:
        raise SdkbError("header record_count does not match file size")
    return hdr


def read_sdkb(path: str | os.PathLike) -> tuple[SdkbHeader, list[PuzzleRecord]]:
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = read_header(f, size)
        data = f.read()
    recs = [parse_record(i, data[i * RECORD_SIZE:(i + 1) * RECORD_SIZE]) for i in range(hdr.record_count)]
    return hdr, recs


def iter_records(path: str | os.PathLike) -> Iterator[PuzzleRecord]:
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        hdr = read_header(f, size)
        for i in range(hdr.record_count):
            yield parse_record(i, f.read(RECORD_SIZE))


def validate_file(path: str | os.PathLike) -> list[str]:
    """Run the full SDKB_FORMAT §6.2 checklist. Returns a list of problems (empty = OK)."""
    problems: list[str] = []
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        try:
            hdr = read_header(f, size)
        except SdkbError as e:
            return [str(e)]
        seen: dict[int, int] = {}
        for i in range(hdr.record_count):
            raw = f.read(RECORD_SIZE)
            try:
                rec = parse_record(i, raw)
            except SdkbError as e:
                problems.append(str(e))
                continue
            if sum(1 for c in rec.cells if c) != rec.clues:
                problems.append(f"record {i}: clues mismatch")
            if rec.is_minimal not in (0, 1):
                problems.append(f"record {i}: invalid is_minimal {rec.is_minimal}")
            if rec.minlex_hash in seen:
                problems.append(f"record {i}: duplicate minlex_hash (first at {seen[rec.minlex_hash]})")
            else:
                seen[rec.minlex_hash] = i
    return problems


# ---------------------------------------------------------------- writing
def write_payloads_inplace(path: str | os.PathLike, updates: Mapping[int, Payload]) -> None:
    """Overwrite only bytes 51..59 of the given records, in place."""
    size = os.path.getsize(path)
    with open(path, "r+b") as f:
        hdr = read_header(f, size)
        for idx in sorted(updates):
            if not (0 <= idx < hdr.record_count):
                raise SdkbError(f"record index {idx} out of range")
            f.seek(HEADER_SIZE + idx * RECORD_SIZE + PAYLOAD_OFFSET)
            f.write(pack_payload(updates[idx]))


def score_copy_out(
    in_path: str | os.PathLike,
    out_path: str | os.PathLike,
    score_fn: Callable[[PuzzleRecord], Payload | None],
) -> None:
    """Copy ``in_path`` to ``out_path`` atomically, replacing scorer bytes.

    ``score_fn`` returns a payload, or None to keep the existing payload bytes.
    """
    size = os.path.getsize(in_path)
    tmp_path = os.fspath(out_path) + ".tmp"
    try:
        with open(in_path, "rb") as fin, open(tmp_path, "wb") as fout:
            hdr = read_header(fin, size)
            fout.write(hdr.raw)
            for i in range(hdr.record_count):
                raw = fin.read(RECORD_SIZE)
                rec = parse_record(i, raw)
                payload = score_fn(rec)
                if payload is None:
                    fout.write(raw)
                else:
                    fout.write(raw[:PAYLOAD_OFFSET] + pack_payload(payload))
        os.replace(tmp_path, out_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def write_sdkb(path: str | os.PathLike, header: SdkbHeader, raw_records: Sequence[bytes]) -> None:
    """Write a new .sdkb file (used for tests and golden sets)."""
    if header.record_count != len(raw_records):
        raise SdkbError("record_count mismatch")
    with open(path, "wb") as f:
        f.write(header.raw)
        for r in raw_records:
            if len(r) != RECORD_SIZE:
                raise SdkbError("bad record size")
            f.write(r)


# ---------------------------------------------------------------- text
_EMPTY_CHARS = ".0-"


def parse_grid(text: str) -> list[int]:
    """Parse 81 cells; '.', '0', '-' = empty; whitespace ignored (matches generator parse_grid)."""
    cells: list[int] = []
    for ch in text:
        if ch.isspace():
            continue
        if "1" <= ch <= "9":
            cells.append(ord(ch) - 48)
        elif ch in _EMPTY_CHARS:
            cells.append(0)
        else:
            raise SdkbError(f"invalid character {ch!r} in grid")
        if len(cells) > 81:
            raise SdkbError("grid has more than 81 cells")
    if len(cells) != 81:
        raise SdkbError(f"grid has {len(cells)} cells, expected 81")
    return cells


def load_txt(path: str | os.PathLike) -> list[list[int]]:
    """Load one 81-cell puzzle per line. Blank lines and '#' comments are skipped.

    Anything after the first 81 grid characters on a line that is separated by
    whitespace or a comma (e.g. a rating column) is ignored.
    """
    out: list[list[int]] = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            token = s.replace(",", " ").split()[0]
            try:
                out.append(parse_grid(token))
            except SdkbError as e:
                raise SdkbError(f"{path}:{lineno}: {e}") from None
    return out

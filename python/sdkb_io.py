"""Binary .sdkb v1 reader/validator/writer and 81-char .txt loader.

Implements the frozen contract in docs/SDKB_FORMAT.md verbatim:
  - 32-byte header  : <4sHBBQ16s
  - 60-byte record  : <41sQBBBHHI
  - 9-byte payload  : <BHHI at record byte offset 51..59 (scorer-owned)
"""

from __future__ import annotations

import os
import struct
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

HEADER_FMT = "<4sHBBQ16s"
RECORD_FMT = "<41sQBBBHHI"
PAYLOAD_FMT = "<BHHI"

HEADER_SIZE = 32
RECORD_SIZE = 60
PAYLOAD_OFFSET = 51
PAYLOAD_SIZE = 9

MAGIC = b"SDKB"
VERSION = 1

Payload = tuple[int, int, int, int]  # (difficulty_tier, max_step_score, decayed_sum, technique_mask)


class SdkbFormatError(ValueError):
    """Raised when a .sdkb file or record violates the v1 binary contract."""


@dataclass(frozen=True)
class SdkbHeader:
    version: int
    dedup_mode: int
    flags: int
    record_count: int
    raw: bytes


@dataclass(frozen=True)
class PuzzleRecord:
    index: int
    cells: tuple[int, ...]
    minlex_hash: int
    clues: int
    is_minimal: int
    payload: Payload
    raw: bytes


def unpack_grid81(packed41: bytes) -> list[int]:
    """Unpack 41 nibble-packed bytes into 81 ints in 0..9."""
    if len(packed41) != 41:
        raise SdkbFormatError(f"packed_puzzle must be 41 bytes, got {len(packed41)}")
    if packed41[40] & 0xF0:
        raise SdkbFormatError("packed_puzzle[40] high nibble must be 0")

    cells = [0] * 81
    for k in range(40):
        b = packed41[k]
        lo = b & 0x0F
        hi = (b >> 4) & 0x0F
        if lo > 9 or hi > 9:
            raise SdkbFormatError(
                f"Invalid cell value in byte {k}: lo={lo}, hi={hi}"
            )
        cells[2 * k] = lo
        cells[2 * k + 1] = hi

    last = packed41[40] & 0x0F
    if last > 9:
        raise SdkbFormatError(f"Invalid cell value at cell 80: {last}")
    cells[80] = last
    return cells


def pack_grid81(cells: Sequence[int]) -> bytes:
    """Pack 81 ints in 0..9 into 41 nibble-packed bytes."""
    if len(cells) != 81:
        raise SdkbFormatError(f"cells must have length 81, got {len(cells)}")
    out = bytearray(41)
    for k in range(40):
        c0 = cells[2 * k]
        c1 = cells[2 * k + 1]
        if not (0 <= c0 <= 9 and 0 <= c1 <= 9):
            raise SdkbFormatError(f"Cell values out of range 0..9 at pair {k}")
        out[k] = (c0 & 0x0F) | ((c1 & 0x0F) << 4)
    c80 = cells[80]
    if not (0 <= c80 <= 9):
        raise SdkbFormatError(f"Cell 80 out of range 0..9: {c80}")
    out[40] = c80 & 0x0F
    return bytes(out)


def validate_payload(payload: Payload) -> None:
    """Check that payload values fit in (uint8, uint16, uint16, uint32)."""
    tier, max_step, decayed_sum, tech_mask = payload
    if not (0 <= tier <= 0xFF):
        raise ValueError(f"difficulty_tier out of uint8 range: {tier}")
    if not (0 <= max_step <= 0xFFFF):
        raise ValueError(f"max_step_score out of uint16 range: {max_step}")
    if not (0 <= decayed_sum <= 0xFFFF):
        raise ValueError(f"decayed_sum out of uint16 range: {decayed_sum}")
    if not (0 <= tech_mask <= 0xFFFFFFFF):
        raise ValueError(f"technique_mask out of uint32 range: {tech_mask}")


def _parse_header_bytes(hdr_bytes: bytes, file_size: int | None = None) -> SdkbHeader:
    if len(hdr_bytes) != HEADER_SIZE:
        raise SdkbFormatError(
            f"Truncated SDKB header: expected {HEADER_SIZE} bytes, got {len(hdr_bytes)}"
        )
    magic, version, dedup_mode, flags, record_count, _reserved = struct.unpack(
        HEADER_FMT, hdr_bytes
    )
    if magic != MAGIC:
        raise SdkbFormatError(f"Invalid SDKB magic: {magic!r}")
    if version != VERSION:
        raise SdkbFormatError(f"Unsupported SDKB version: {version}")
    if dedup_mode not in (0, 1):
        raise SdkbFormatError(f"Invalid dedup_mode: {dedup_mode}")

    if file_size is not None:
        if file_size < HEADER_SIZE or (file_size - HEADER_SIZE) % RECORD_SIZE != 0:
            raise SdkbFormatError(f"Corrupt .sdkb file size: {file_size}")
        expected_count = (file_size - HEADER_SIZE) // RECORD_SIZE
        if expected_count != record_count:
            raise SdkbFormatError(
                f"Header record_count ({record_count}) != file records ({expected_count})"
            )

    return SdkbHeader(
        version=version,
        dedup_mode=dedup_mode,
        flags=flags,
        record_count=record_count,
        raw=hdr_bytes,
    )


def read_header(path: str | os.PathLike[str]) -> SdkbHeader:
    """Read and validate the 32-byte .sdkb header against the file size."""
    p = Path(path)
    file_size = p.stat().st_size
    if file_size < HEADER_SIZE:
        raise SdkbFormatError(f"File smaller than 32-byte header: {file_size}")
    with p.open("rb") as f:
        hdr_bytes = f.read(HEADER_SIZE)
    return _parse_header_bytes(hdr_bytes, file_size=file_size)


def iter_records(path: str | os.PathLike[str]) -> Iterator[PuzzleRecord]:
    """Stream all validated PuzzleRecord entries from a .sdkb file."""
    p = Path(path)
    file_size = p.stat().st_size
    with p.open("rb") as f:
        hdr = _parse_header_bytes(f.read(HEADER_SIZE), file_size=file_size)
        for idx in range(hdr.record_count):
            raw = f.read(RECORD_SIZE)
            if len(raw) != RECORD_SIZE:
                raise SdkbFormatError(f"Truncated record at index {idx}")
            packed, minlex_hash, clues, is_minimal, tier, max_step, decayed, mask = (
                struct.unpack(RECORD_FMT, raw)
            )
            cells = tuple(unpack_grid81(packed))
            yield PuzzleRecord(
                index=idx,
                cells=cells,
                minlex_hash=minlex_hash,
                clues=clues,
                is_minimal=is_minimal,
                payload=(tier, max_step, decayed, mask),
                raw=raw,
            )


def validate_file(path: str | os.PathLike[str]) -> list[str]:
    """Run the full SDKB_FORMAT.md §6.2 integrity checklist.

    Returns a list of error strings (empty list means valid).
    """
    errors: list[str] = []
    p = Path(path)
    if not p.is_file():
        return [f"File does not exist: {p}"]

    file_size = p.stat().st_size
    if file_size < HEADER_SIZE:
        return [f"file_size ({file_size}) < {HEADER_SIZE}"]

    with p.open("rb") as f:
        hdr_bytes = f.read(HEADER_SIZE)
        try:
            hdr = _parse_header_bytes(hdr_bytes, file_size=file_size)
        except SdkbFormatError as exc:
            return [str(exc)]

        seen_hashes: set[int] = set()
        for idx in range(hdr.record_count):
            raw = f.read(RECORD_SIZE)
            if len(raw) != RECORD_SIZE:
                errors.append(f"Record {idx}: truncated ({len(raw)} bytes)")
                break
            packed, minlex_hash, clues, is_minimal, *_ = struct.unpack(RECORD_FMT, raw)
            if packed[40] & 0xF0:
                errors.append(f"Record {idx}: packed_puzzle[40] high nibble non-zero")
                continue
            try:
                cells = unpack_grid81(packed)
            except SdkbFormatError as exc:
                errors.append(f"Record {idx}: {exc}")
                continue

            actual_clues = sum(1 for c in cells if c != 0)
            if actual_clues != clues:
                errors.append(
                    f"Record {idx}: clues field ({clues}) != actual ({actual_clues})"
                )
            if is_minimal not in (0, 1):
                errors.append(f"Record {idx}: invalid is_minimal ({is_minimal})")
            if minlex_hash in seen_hashes:
                errors.append(f"Record {idx}: duplicate minlex_hash {minlex_hash:#018x}")
            else:
                seen_hashes.add(minlex_hash)

    return errors


def write_payloads_inplace(
    path: str | os.PathLike[str], updates: Mapping[int, Payload]
) -> None:
    """Write 9-byte payloads directly into bytes [51..59] of specified records."""
    hdr = read_header(path)
    for idx, payload in updates.items():
        if not (0 <= idx < hdr.record_count):
            raise IndexError(f"Record index {idx} out of range 0..{hdr.record_count - 1}")
        validate_payload(payload)

    with open(path, "r+b") as f:
        for idx, payload in updates.items():
            offset = HEADER_SIZE + idx * RECORD_SIZE + PAYLOAD_OFFSET
            f.seek(offset)
            f.write(struct.pack(PAYLOAD_FMT, *payload))


def score_copy_out(
    in_path: str | os.PathLike[str],
    out_path: str | os.PathLike[str],
    score_fn: Callable[[PuzzleRecord], Payload],
) -> int:
    """Copy a .sdkb shard atomically, updating ONLY scorer-owned bytes [51..59].

    Returns the number of records written.
    """
    src = Path(in_path)
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.with_name(dst.name + ".tmp")

    file_size = src.stat().st_size
    with src.open("rb") as fin, tmp_path.open("wb") as fout:
        hdr_bytes = fin.read(HEADER_SIZE)
        hdr = _parse_header_bytes(hdr_bytes, file_size=file_size)
        fout.write(hdr_bytes)  # preserve header verbatim

        for idx in range(hdr.record_count):
            raw = fin.read(RECORD_SIZE)
            packed, minlex_hash, clues, is_minimal, tier, max_step, decayed, mask = (
                struct.unpack(RECORD_FMT, raw)
            )
            rec = PuzzleRecord(
                index=idx,
                cells=tuple(unpack_grid81(packed)),
                minlex_hash=minlex_hash,
                clues=clues,
                is_minimal=is_minimal,
                payload=(tier, max_step, decayed, mask),
                raw=raw,
            )
            new_payload = score_fn(rec)
            validate_payload(new_payload)

            buf = bytearray(raw)
            struct.pack_into(PAYLOAD_FMT, buf, PAYLOAD_OFFSET, *new_payload)
            fout.write(buf)

    os.replace(tmp_path, dst)
    return hdr.record_count


def write_sdkb(
    out_path: str | os.PathLike[str],
    records: Sequence[PuzzleRecord],
    *,
    dedup_mode: int = 0,
    flags: int = 0x01,
    zero_payload: bool = True,
) -> int:
    """Write a validated .sdkb v1 shard atomically from PuzzleRecord entries.

    Preserves each record's generator-owned bytes [0..50] verbatim, verifies
    unique minlex_hash across all written records, and optionally zeroes bytes [51..59].
    """
    if dedup_mode not in (0, 1):
        raise ValueError(f"Invalid dedup_mode: {dedup_mode} (expected 0 or 1)")
    if not (0 <= flags <= 0xFF):
        raise ValueError(f"flags out of uint8 range: {flags}")

    seen_hashes: set[int] = set()
    for idx, rec in enumerate(records):
        if len(rec.raw) != RECORD_SIZE:
            raise SdkbFormatError(
                f"Record {idx}: raw length must be {RECORD_SIZE}, got {len(rec.raw)}"
            )
        if rec.minlex_hash in seen_hashes:
            raise SdkbFormatError(
                f"Record {idx}: duplicate minlex_hash {rec.minlex_hash:#018x}"
            )
        seen_hashes.add(rec.minlex_hash)

    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.with_name(dst.name + ".tmp")

    hdr_bytes = struct.pack(
        HEADER_FMT, MAGIC, VERSION, dedup_mode, flags, len(records), b"\x00" * 16
    )
    zero_bytes = b"\x00" * PAYLOAD_SIZE
    with tmp_path.open("wb") as fout:
        fout.write(hdr_bytes)
        for rec in records:
            if zero_payload:
                fout.write(rec.raw[:PAYLOAD_OFFSET])
                fout.write(zero_bytes)
            else:
                fout.write(rec.raw)

    os.replace(tmp_path, dst)
    return len(records)


def parse_grid_str(text: str) -> list[int]:
    """Parse an 81-cell Sudoku string ('.', '0', '-' = empty; whitespace ignored)."""
    cells: list[int] = []
    for ch in text:
        if ch in " \t\r\n":
            continue
        if "1" <= ch <= "9":
            cells.append(ord(ch) - ord("0"))
        elif ch in ".0-":
            cells.append(0)
        else:
            raise ValueError(f"Unexpected character in grid string: {ch!r}")
    if len(cells) != 81:
        raise ValueError(f"Expected 81 cells in grid string, got {len(cells)}")
    return cells


def load_txt(path: str | os.PathLike[str]) -> list[list[int]]:
    """Load 81-char puzzles from a text file (skips blank lines and '#' comments)."""
    puzzles: list[list[int]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line_no, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                puzzles.append(parse_grid_str(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{line_no}: {exc}") from exc
    return puzzles

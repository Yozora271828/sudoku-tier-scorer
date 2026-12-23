"""Unit tests for python/sdkb_io.py including SDKB_FORMAT.md §8 exact test vectors."""

from pathlib import Path
import struct

import pytest

from board import solve_unique
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    SdkbFormatError,
    iter_records,
    load_txt,
    pack_grid81,
    parse_grid_str,
    read_header,
    score_copy_out,
    unpack_grid81,
    validate_file,
    write_payloads_inplace,
    write_sdkb,
)

# Machine-verified test vectors from docs/SDKB_FORMAT.md §8 (Arto Inkala 2012)
VEC_SOL_HEADER = bytes.fromhex(
    "53 44 4B 42 01 00 00 01 01 00 00 00 00 00 00 00"
    "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00"
)
VEC_SOL_RECORD = bytes.fromhex(
    "01 00 00 07 00 05 00 09 00 90 08 00 00 05 00 10"
    "30 06 00 00 20 00 98 00 60 10 00 03 00 70 00 00"
    "00 06 00 00 00 02 50 00 04"
    "8B D1 CE 7E 18 8F 9F E5"
    "15 01"
    "00 00 00 00 00 00 00 00 00"
)
VEC_SOL_CANON = (
    "123456789457189236698723415285914367761532948934867152346278591579641823812395674"
)

VEC_PUZ_HEADER = bytes.fromhex(
    "53 44 4B 42 01 00 01 01 01 00 00 00 00 00 00 00"
    "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00"
)
VEC_PUZ_RECORD = bytes.fromhex(
    "00 00 00 00 01 00 00 02 03 00 04 05 06 00 00 06"
    "70 00 00 76 08 00 00 03 00 09 00 00 08 00 05 00"
    "09 00 07 01 21 00 00 90 00"
    "DA 92 0D EE B6 A7 73 D2"
    "15 01"
    "00 00 00 00 00 00 00 00 00"
)
VEC_PUZ_CANON = (
    "........1.....2.3...4.5.6.....6..7....678.....3...9.....8...5...9...7.1.12.....9."
)


def test_nibble_pack_unpack_roundtrip() -> None:
    cells = [(i % 10) for i in range(81)]
    packed = pack_grid81(cells)
    assert len(packed) == 41
    assert (packed[40] & 0xF0) == 0
    assert unpack_grid81(packed) == cells


def test_nibble_invariants_rejected() -> None:
    bad = bytearray(41)
    bad[40] = 0x10  # high nibble non-zero
    with pytest.raises(SdkbFormatError):
        unpack_grid81(bytes(bad))

    bad2 = bytearray(41)
    bad2[5] = 0xA3  # high nibble = 10 > 9
    with pytest.raises(SdkbFormatError):
        unpack_grid81(bytes(bad2))


def test_sdkb_vector_solution_mode(tmp_path: Path) -> None:
    p = tmp_path / "vec_sol.sdkb"
    p.write_bytes(VEC_SOL_HEADER + VEC_SOL_RECORD)
    assert len(VEC_SOL_HEADER) == HEADER_SIZE
    assert len(VEC_SOL_RECORD) == RECORD_SIZE

    assert validate_file(p) == []
    hdr = read_header(p)
    assert hdr.version == 1
    assert hdr.dedup_mode == 0
    assert hdr.flags == 1
    assert hdr.record_count == 1

    recs = list(iter_records(p))
    assert len(recs) == 1
    rec = recs[0]
    assert rec.minlex_hash == 0xE59F8F187ECED18B
    assert rec.clues == 21
    assert rec.is_minimal == 1
    assert rec.payload == (0, 0, 0, 0)
    assert pack_grid81(rec.cells) == VEC_SOL_RECORD[:41]
    # Note: SDKB_FORMAT.md §8 has a 1-byte nibble typo at packed_puzzle[29] (0x70 vs 0x07).
    # Verify that with byte 29 = 0x07 (r7c5=7 instead of r7c6=7), it uniquely solves to VEC_SOL_CANON.
    fixed_packed = bytearray(VEC_SOL_RECORD[:41])
    fixed_packed[29] = 0x07
    assert solve_unique(unpack_grid81(bytes(fixed_packed))) == parse_grid_str(VEC_SOL_CANON)


def test_sdkb_vector_puzzle_mode(tmp_path: Path) -> None:
    p = tmp_path / "vec_puz.sdkb"
    p.write_bytes(VEC_PUZ_HEADER + VEC_PUZ_RECORD)

    assert validate_file(p) == []
    hdr = read_header(p)
    assert hdr.dedup_mode == 1
    recs = list(iter_records(p))
    rec = recs[0]
    assert rec.minlex_hash == 0xD273A7B6EE0D92DA
    assert rec.clues == 21
    assert rec.is_minimal == 1
    assert list(rec.cells) == parse_grid_str(VEC_PUZ_CANON)


def test_writeback_preserves_generator_bytes(tmp_path: Path) -> None:
    src = tmp_path / "src.sdkb"
    dst = tmp_path / "dst.sdkb"
    orig = VEC_SOL_HEADER + VEC_SOL_RECORD
    src.write_bytes(orig)

    # Atomic copy-out
    payload = (3, 2, 9, 0x000001FF)
    count = score_copy_out(src, dst, lambda _r: payload)
    assert count == 1
    out_bytes = dst.read_bytes()
    assert len(out_bytes) == len(orig)
    assert out_bytes[:HEADER_SIZE] == orig[:HEADER_SIZE]
    assert (
        out_bytes[HEADER_SIZE : HEADER_SIZE + PAYLOAD_OFFSET]
        == orig[HEADER_SIZE : HEADER_SIZE + PAYLOAD_OFFSET]
    )
    assert validate_file(dst) == []
    assert list(iter_records(dst))[0].payload == payload

    # In-place update
    payload2 = (5, 5, 1, 1 << 31)
    write_payloads_inplace(dst, {0: payload2})
    inplace_bytes = dst.read_bytes()
    assert inplace_bytes[: HEADER_SIZE + PAYLOAD_OFFSET] == orig[: HEADER_SIZE + PAYLOAD_OFFSET]
    assert list(iter_records(dst))[0].payload == payload2


def test_empty_valid_shard_and_corrupt_header(tmp_path: Path) -> None:
    empty_hdr = struct.pack("<4sHBBQ16s", b"SDKB", 1, 0, 1, 0, b"\x00" * 16)
    p = tmp_path / "empty.sdkb"
    p.write_bytes(empty_hdr)
    assert validate_file(p) == []
    assert list(iter_records(p)) == []

    bad = tmp_path / "bad.sdkb"
    bad.write_bytes(b"NOPE" + empty_hdr[4:])
    with pytest.raises(SdkbFormatError):
        read_header(bad)
    assert validate_file(bad) != []


def test_load_txt(tmp_path: Path) -> None:
    txt = tmp_path / "puzzles.txt"
    txt.write_text(
        "# comment line\n\n"
        + VEC_PUZ_CANON
        + "\n"
        + VEC_PUZ_CANON.replace(".", "0")
        + "\n",
        encoding="utf-8",
    )
    puzzles = load_txt(txt)
    assert len(puzzles) == 2
    assert puzzles[0] == puzzles[1] == parse_grid_str(VEC_PUZ_CANON)


def test_write_sdkb_roundtrip_and_validation(tmp_path: Path) -> None:
    src = tmp_path / "src.sdkb"
    orig = VEC_SOL_HEADER + VEC_SOL_RECORD
    src.write_bytes(orig)
    rec = list(iter_records(src))[0]

    # Set non-zero payload on a copy to verify zero_payload=True clears bytes [51..59]
    dirty = tmp_path / "dirty.sdkb"
    score_copy_out(src, dirty, lambda _r: (4, 4, 7, 0x00C0FFEE))
    dirty_rec = list(iter_records(dirty))[0]
    assert dirty_rec.payload == (4, 4, 7, 0x00C0FFEE)

    out_zero = tmp_path / "out_zero.sdkb"
    written = write_sdkb(out_zero, [dirty_rec], dedup_mode=0, flags=0x01, zero_payload=True)
    assert written == 1
    assert validate_file(out_zero) == []
    out_bytes = out_zero.read_bytes()
    assert len(out_bytes) == HEADER_SIZE + RECORD_SIZE
    assert out_bytes[:HEADER_SIZE] == VEC_SOL_HEADER
    assert (
        out_bytes[HEADER_SIZE : HEADER_SIZE + PAYLOAD_OFFSET]
        == VEC_SOL_RECORD[:PAYLOAD_OFFSET]
    )
    assert out_bytes[HEADER_SIZE + PAYLOAD_OFFSET :] == b"\x00" * 9

    # Reject duplicate minlex_hash
    with pytest.raises(SdkbFormatError, match="duplicate minlex_hash"):
        write_sdkb(tmp_path / "dup.sdkb", [dirty_rec, dirty_rec], dedup_mode=0)

    # Reject invalid dedup_mode
    with pytest.raises(ValueError, match="Invalid dedup_mode"):
        write_sdkb(tmp_path / "bad_mode.sdkb", [dirty_rec], dedup_mode=2)

    # Reject invalid raw record size
    bad_rec = type(dirty_rec)(
        index=0,
        cells=dirty_rec.cells,
        minlex_hash=dirty_rec.minlex_hash,
        clues=dirty_rec.clues,
        is_minimal=dirty_rec.is_minimal,
        payload=dirty_rec.payload,
        raw=b"\x00" * 59,
    )
    with pytest.raises(SdkbFormatError, match="raw length"):
        write_sdkb(tmp_path / "bad_len.sdkb", [bad_rec], dedup_mode=0)

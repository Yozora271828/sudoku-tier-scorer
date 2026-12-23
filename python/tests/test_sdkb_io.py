"""Tests for python/sdkb_io.py (P0.3), including SDKB_FORMAT §8 test vectors."""

import pytest

from board import solve_unique
from sdkb_io import (
    HEADER_SIZE,
    PAYLOAD_OFFSET,
    RECORD_SIZE,
    PuzzleRecord,
    SdkbError,
    SdkbHeader,
    load_txt,
    pack_grid81,
    parse_grid,
    parse_header,
    parse_record,
    read_sdkb,
    score_copy_out,
    unpack_grid81,
    validate_file,
    write_payloads_inplace,
    write_sdkb,
)

# Verified test vectors from docs/SDKB_FORMAT.md §8 (Arto Inkala 2012)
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
VEC_CANON_SOLUTION = (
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
VEC_PUZ_MINLEX = (
    "........1.....2.3...4.5.6.....6..7....678.....3...9.....8...5...9...7.1.12.....9."
)


def test_sdkb_format_vector_solution_mode(tmp_path):
    p = tmp_path / "vec_sol.sdkb"
    p.write_bytes(VEC_SOL_HEADER + VEC_SOL_RECORD)
    assert validate_file(p) == []

    hdr, recs = read_sdkb(p)
    assert hdr.version == 1
    assert hdr.dedup_mode == 0
    assert hdr.flags == 1
    assert hdr.record_count == 1

    r = recs[0]
    assert r.clues == 21
    assert r.is_minimal == 1
    assert r.minlex_hash == 0xE59F8F187ECED18B
    assert r.payload == (0, 0, 0, 0)
    assert pack_grid81(r.cells) == VEC_SOL_RECORD[:41]

    # Note: docs/SDKB_FORMAT.md §8 has a 1-byte nibble typo at byte 29 (0x70 instead of 0x07),
    # which places clue 7 at cell 59 instead of cell 58. With byte 29 = 0x07, solving yields
    # the exact canonical Minlex solution from §8.
    fixed_packed = bytearray(VEC_SOL_RECORD[:41])
    fixed_packed[29] = 0x07
    sol = solve_unique(unpack_grid81(bytes(fixed_packed)))
    assert sol is not None
    assert "".join(str(d) for d in sol) == VEC_CANON_SOLUTION


def test_sdkb_format_vector_puzzle_mode(tmp_path):
    p = tmp_path / "vec_puz.sdkb"
    p.write_bytes(VEC_PUZ_HEADER + VEC_PUZ_RECORD)
    assert validate_file(p) == []

    hdr, recs = read_sdkb(p)
    assert hdr.dedup_mode == 1
    r = recs[0]
    assert r.clues == 21
    assert r.is_minimal == 1
    assert r.minlex_hash == 0xD273A7B6EE0D92DA
    assert list(r.cells) == parse_grid(VEC_PUZ_MINLEX)
    assert pack_grid81(r.cells) == VEC_PUZ_RECORD[:41]


def test_nibble_pack_unpack_and_invariants():
    cells = [(i * 7) % 10 for i in range(81)]
    packed = pack_grid81(cells)
    assert len(packed) == 41
    assert (packed[40] & 0xF0) == 0
    assert unpack_grid81(packed) == cells

    # High nibble non-zero in byte 40 -> error
    bad = bytearray(packed)
    bad[40] |= 0x10
    with pytest.raises(SdkbError):
        unpack_grid81(bytes(bad))

    # Nibble value > 9 -> error in parse_record
    bad_rec = bytearray(VEC_PUZ_RECORD)
    bad_rec[0] = 0x0A  # cell 0 = 10
    with pytest.raises(SdkbError):
        parse_record(0, bytes(bad_rec))


def test_header_and_file_validation_errors(tmp_path):
    # Empty valid file (record_count = 0)
    empty = tmp_path / "empty.sdkb"
    write_sdkb(empty, SdkbHeader.build(0, dedup_mode=0), [])
    assert validate_file(empty) == []

    # Bad magic
    bad_magic = bytearray(VEC_SOL_HEADER)
    bad_magic[0] = ord("X")
    with pytest.raises(SdkbError):
        parse_header(bytes(bad_magic))

    # Wrong version
    bad_ver = bytearray(VEC_SOL_HEADER)
    bad_ver[4] = 2
    with pytest.raises(SdkbError):
        parse_header(bytes(bad_ver))

    # Bad dedup_mode
    bad_mode = bytearray(VEC_SOL_HEADER)
    bad_mode[6] = 2
    with pytest.raises(SdkbError):
        parse_header(bytes(bad_mode))

    # Truncated file
    trunc = tmp_path / "trunc.sdkb"
    trunc.write_bytes(VEC_SOL_HEADER + VEC_SOL_RECORD[:50])
    assert validate_file(trunc) != []

    # Duplicate minlex_hash
    dup = tmp_path / "dup.sdkb"
    write_sdkb(dup, SdkbHeader.build(2, dedup_mode=0), [VEC_SOL_RECORD, VEC_SOL_RECORD])
    probs = validate_file(dup)
    assert any("duplicate minlex_hash" in p for p in probs)


def test_copy_out_and_inplace_preserve_bytes_0_to_50(tmp_path):
    # Two distinct records
    rec0 = VEC_SOL_RECORD
    rec1 = PuzzleRecord.build_raw(parse_grid(VEC_PUZ_MINLEX), 0x1122334455667788, is_minimal=1)
    src = tmp_path / "bank.sdkb"
    write_sdkb(src, SdkbHeader.build(2, dedup_mode=0), [rec0, rec1])
    orig = src.read_bytes()

    # Copy-out update
    dst = tmp_path / "scored.sdkb"
    p0 = (3, 2, 9, 0x0000003F)
    p1 = (5, 5, 1, 0x80000007)
    score_copy_out(src, dst, lambda r: p0 if r.index == 0 else p1)
    out = dst.read_bytes()

    assert len(out) == len(orig)
    assert out[:HEADER_SIZE] == orig[:HEADER_SIZE]
    for i in range(2):
        off = HEADER_SIZE + i * RECORD_SIZE
        assert out[off : off + PAYLOAD_OFFSET] == orig[off : off + PAYLOAD_OFFSET]
    _, recs = read_sdkb(dst)
    assert recs[0].payload == p0
    assert recs[1].payload == p1

    # In-place update on record 1 only
    p1_new = (4, 4, 2, 0x01C00007)
    write_payloads_inplace(dst, {1: p1_new})
    out2 = dst.read_bytes()
    assert out2[: HEADER_SIZE + RECORD_SIZE] == out[: HEADER_SIZE + RECORD_SIZE]
    assert out2[HEADER_SIZE + RECORD_SIZE : HEADER_SIZE + RECORD_SIZE + PAYLOAD_OFFSET] == orig[
        HEADER_SIZE + RECORD_SIZE : HEADER_SIZE + RECORD_SIZE + PAYLOAD_OFFSET
    ]
    _, recs2 = read_sdkb(dst)
    assert recs2[0].payload == p0
    assert recs2[1].payload == p1_new


def test_load_txt(tmp_path):
    txt = tmp_path / "puzzles.txt"
    txt.write_text(
        "# comment line\n"
        "\n"
        f"{VEC_PUZ_MINLEX}  # trailing info\n"
        f"{VEC_PUZ_MINLEX.replace('.', '-')},rating=9.5\n",
        encoding="utf-8",
    )
    grids = load_txt(txt)
    assert len(grids) == 2
    assert grids[0] == grids[1] == parse_grid(VEC_PUZ_MINLEX)

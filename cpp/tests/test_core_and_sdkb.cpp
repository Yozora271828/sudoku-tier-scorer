#include <array>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

#include "core/board.hpp"
#include "core/solver.hpp"
#include "core/tables.hpp"
#include "storage/sdkb.hpp"

using namespace sudoku;

#define CHECK(cond)                                                                        \
    do {                                                                                   \
        if (!(cond)) {                                                                     \
            std::cerr << "CHECK FAILED at " << __FILE__ << ":" << __LINE__ << ": " #cond   \
                      << "\n";                                                             \
            return 1;                                                                      \
        }                                                                                  \
    } while (0)

namespace {

std::vector<uint8_t> hex_to_bytes(std::string_view hex) {
    std::vector<uint8_t> out;
    auto nib = [](char c) -> uint8_t {
        if (c >= '0' && c <= '9') return static_cast<uint8_t>(c - '0');
        if (c >= 'a' && c <= 'f') return static_cast<uint8_t>(10 + c - 'a');
        if (c >= 'A' && c <= 'F') return static_cast<uint8_t>(10 + c - 'A');
        throw std::invalid_argument("Invalid hex char");
    };
    int hi = -1;
    for (char c : hex) {
        if (c == ' ' || c == '\n' || c == '\r' || c == '\t') continue;
        if (hi < 0) {
            hi = nib(c);
        } else {
            out.push_back(static_cast<uint8_t>((hi << 4) | nib(c)));
            hi = -1;
        }
    }
    return out;
}

int test_tables() {
    for (int u = 0; u < kUnits; ++u) {
        std::set<uint8_t> seen;
        for (int i = 0; i < 9; ++i) {
            uint8_t c = UNITS[u][i];
            CHECK(c < kCells);
            if (i > 0) CHECK(UNITS[u][i - 1] < c);  // strictly ascending
            seen.insert(c);
        }
        CHECK(seen.size() == 9);
    }

    for (uint8_t i = 0; i < kCells; ++i) {
        CHECK(PEER_MASK[i].popcount() == 20);
        CHECK(!PEER_MASK[i].test(i));
        for (int k = 0; k < 20; ++k) {
            uint8_t p = PEERS[i][k];
            CHECK(p != i && p < kCells);
            CHECK(PEER_MASK[i].test(p));
            if (k > 0) CHECK(PEERS[i][k - 1] < p);
        }
        CHECK(CELL_UNITS[i][0] < CELL_UNITS[i][1] && CELL_UNITS[i][1] < CELL_UNITS[i][2]);
        CHECK(std::popcount(CELL_UNIT_MASK[i]) == 3);
    }

    CHECK(UR_RECTS.size() == 486);
    CHECK((UR_RECTS[0] == std::array<uint8_t, 4>{0, 1, 27, 28}));
    for (std::size_t i = 0; i < UR_RECTS.size(); ++i) {
        const auto& r = UR_RECTS[i];
        CHECK(r[0] < r[1] && r[1] < r[2] && r[2] < r[3]);
        std::set<uint8_t> boxes = {BOX[r[0]], BOX[r[1]], BOX[r[2]], BOX[r[3]]};
        CHECK(boxes.size() == 2);
        if (i > 0) CHECK(UR_RECTS[i - 1] < r);
    }
    return 0;
}

int test_board_and_oracle() {
    Board b = Board::empty();
    CHECK(b.empty_cells == 81);
    CHECK(b.place(0, 5));
    CHECK(b.empty_cells == 80);
    CHECK(b.values[0] == 5);
    CHECK(b.cands[0] == 0);  // explicitly zeroed on place
    for (uint8_t p : PEERS[0]) {
        CHECK((b.cands[p] & BIT[5]) == 0);
    }
    CHECK(b.eliminate(1, 3));
    CHECK(!b.eliminate(1, 3));
    CHECK((b.cands[1] & BIT[3]) == 0);
    CHECK(!b.place(1, 5));

    // Conflict grid rejected
    std::array<uint8_t, 81> bad{};
    bad[0] = 7;
    bad[1] = 7;
    Board b_bad{};
    CHECK(!Board::from_grid(bad, b_bad));

    // Arto Inkala 2012 unique solution
    const auto inkala = parse_grid_str(
        "800000000003600000070090200050007000000045700000100030001000068008500010090000400");
    const auto inkala_sol = parse_grid_str(
        "812753649943682175675491283154237896369845721287169534521974368438526917796318452");
    std::array<uint8_t, 81> sol{};
    CHECK(solve_unique(inkala, sol));
    CHECK(sol == inkala_sol);
    CHECK(count_solutions(inkala, 2) == 1);

    Board solved_b{};
    CHECK(Board::from_grid(sol, solved_b));
    CHECK(solved_b.is_valid_solution());

    // Empty grid has >=2 solutions
    std::array<uint8_t, 81> empty{};
    CHECK(count_solutions(empty, 2) == 2);
    CHECK(!solve_unique(empty, sol));

    // Impossible grid has 0 solutions
    std::array<uint8_t, 81> impossible{};
    for (uint8_t c = 0; c < 8; ++c) impossible[c] = static_cast<uint8_t>(c + 1);
    impossible[17] = 9;
    CHECK(count_solutions(impossible, 2) == 0);
    CHECK(!solve_unique(impossible, sol));
    return 0;
}

int test_sdkb_vectors_and_io() {
    // Nibble round-trip
    std::array<uint8_t, 81> seq{};
    for (int i = 0; i < 81; ++i) seq[i] = static_cast<uint8_t>(i % 10);
    auto packed = pack_grid81(seq);
    CHECK((packed[40] & 0xF0u) == 0);
    CHECK(unpack_grid81(packed) == seq);

    // Reject high nibble != 0 on byte 40
    bool threw = false;
    auto bad40 = packed;
    bad40[40] = 0x10;
    try {
        (void)unpack_grid81(bad40);
    } catch (const SdkbFormatError&) {
        threw = true;
    }
    CHECK(threw);

    // Reject nibble > 9
    threw = false;
    auto bad_nib = packed;
    bad_nib[5] = 0xA3;
    try {
        (void)unpack_grid81(bad_nib);
    } catch (const SdkbFormatError&) {
        threw = true;
    }
    CHECK(threw);

    // Exact SDKB_FORMAT.md §8 test vectors
    const auto vec_sol_hdr = hex_to_bytes(
        "53 44 4B 42 01 00 00 01 01 00 00 00 00 00 00 00"
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00");
    const auto vec_sol_rec = hex_to_bytes(
        "01 00 00 07 00 05 00 09 00 90 08 00 00 05 00 10"
        "30 06 00 00 20 00 98 00 60 10 00 03 00 70 00 00"
        "00 06 00 00 00 02 50 00 04"
        "8B D1 CE 7E 18 8F 9F E5"
        "15 01"
        "00 00 00 00 00 00 00 00 00");
    const auto vec_puz_hdr = hex_to_bytes(
        "53 44 4B 42 01 00 01 01 01 00 00 00 00 00 00 00"
        "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00");
    const auto vec_puz_rec = hex_to_bytes(
        "00 00 00 00 01 00 00 02 03 00 04 05 06 00 00 06"
        "70 00 00 76 08 00 00 03 00 09 00 00 08 00 05 00"
        "09 00 07 01 21 00 00 90 00"
        "DA 92 0D EE B6 A7 73 D2"
        "15 01"
        "00 00 00 00 00 00 00 00 00");

    const auto tmp_dir = std::filesystem::temp_directory_path() / "sudoku_scorer_cpp_test";
    std::filesystem::create_directories(tmp_dir);

    const auto sol_path = tmp_dir / "vec_sol.sdkb";
    {
        std::ofstream fout(sol_path, std::ios::binary);
        fout.write(reinterpret_cast<const char*>(vec_sol_hdr.data()), static_cast<std::streamsize>(vec_sol_hdr.size()));
        fout.write(reinterpret_cast<const char*>(vec_sol_rec.data()), static_cast<std::streamsize>(vec_sol_rec.size()));
    }
    CHECK(validate_file(sol_path).empty());
    auto hdr = read_header(sol_path);
    CHECK(hdr.version == 1 && hdr.dedup_mode == 0 && hdr.flags == 1 && hdr.record_count == 1);
    auto recs = read_records(sol_path);
    CHECK(recs.size() == 1);
    CHECK(recs[0].minlex_hash == 0xE59F8F187ECED18BULL);
    CHECK(recs[0].clues == 21 && recs[0].is_minimal == 1);
    CHECK((recs[0].payload == Payload{0, 0, 0, 0}));

    // Puzzle mode vector
    const auto puz_path = tmp_dir / "vec_puz.sdkb";
    {
        std::ofstream fout(puz_path, std::ios::binary);
        fout.write(reinterpret_cast<const char*>(vec_puz_hdr.data()), static_cast<std::streamsize>(vec_puz_hdr.size()));
        fout.write(reinterpret_cast<const char*>(vec_puz_rec.data()), static_cast<std::streamsize>(vec_puz_rec.size()));
    }
    CHECK(validate_file(puz_path).empty());
    auto puz_recs = read_records(puz_path);
    CHECK(puz_recs[0].minlex_hash == 0xD273A7B6EE0D92DAULL);
    const auto puz_expected = parse_grid_str(
        "........1.....2.3...4.5.6.....6..7....678.....3...9.....8...5...9...7.1.12.....9.");
    CHECK(puz_recs[0].cells == puz_expected);

    // Atomic copy-out + in-place writeback preserving header + bytes 0..50
    const auto dst_path = tmp_dir / "dst.sdkb";
    const std::array<Payload, 1> pl1 = {Payload{3, 2, 9, 0x000001FFu}};
    CHECK(write_copy_out_atomic(sol_path, dst_path, pl1) == 1);
    CHECK(validate_file(dst_path).empty());
    auto dst_recs = read_records(dst_path);
    CHECK(dst_recs[0].payload == pl1[0]);
    CHECK(std::memcmp(dst_recs[0].raw.data(), vec_sol_rec.data(), kSdkbPayloadOffset) == 0);

    // Second atomic copy-out overwriting existing file (tests Windows MoveFileExW replace)
    const std::array<Payload, 1> pl1b = {Payload{4, 3, 6, 0x00012345u}};
    CHECK(write_copy_out_atomic(sol_path, dst_path, pl1b) == 1);
    CHECK(read_records(dst_path)[0].payload == pl1b[0]);

    // In-place update
    const std::array<std::pair<uint64_t, Payload>, 1> upd = {{{0, Payload{5, 5, 1, 1u << 31}}}};
    write_payloads_inplace(dst_path, upd);
    auto ip_recs = read_records(dst_path);
    CHECK(ip_recs[0].payload == upd[0].second);
    CHECK(std::memcmp(ip_recs[0].raw.data(), vec_sol_rec.data(), kSdkbPayloadOffset) == 0);

    // .txt loader
    const auto txt_path = tmp_dir / "sample.txt";
    {
        std::ofstream fout(txt_path);
        fout << "# comment\n\n"
             << "........1.....2.3...4.5.6.....6..7....678.....3...9.....8...5...9...7.1.12.....9.\n";
    }
    auto grids = load_txt(txt_path);
    CHECK(grids.size() == 1 && grids[0] == puz_expected);

    std::error_code ec;
    std::filesystem::remove_all(tmp_dir, ec);
    return 0;
}

}  // namespace

int main() {
    if (test_tables() != 0) return 1;
    if (test_board_and_oracle() != 0) return 1;
    if (test_sdkb_vectors_and_io() != 0) return 1;
    std::cout << "test_core_and_sdkb: ALL PASS\n";
    return 0;
}

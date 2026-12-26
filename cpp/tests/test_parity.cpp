#include <array>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "scorer/engine.hpp"
#include "storage/sdkb.hpp"

using namespace sudoku;

namespace {

struct ExpectedRow {
    uint64_t record_idx = 0;
    std::string minlex_hash;
    uint8_t clues = 0;
    uint8_t is_minimal = 0;
    uint8_t base_tier = 0;
    uint8_t final_tier = 0;
    uint16_t stalls_t2 = 0;
    uint16_t stalls_t3 = 0;
    uint16_t stalls_t4 = 0;
    uint32_t total_steps = 0;
    uint32_t fill_steps = 0;
    uint32_t elim_steps = 0;
    uint32_t cands_removed = 0;
    std::string technique_mask_hex;
};

std::string hex64(uint64_t v) {
    std::ostringstream oss;
    oss << std::hex << std::nouppercase << std::setfill('0') << std::setw(16) << v;
    return oss.str();
}

std::string hex32(uint32_t v) {
    std::ostringstream oss;
    oss << std::hex << std::nouppercase << std::setfill('0') << std::setw(8) << v;
    return oss.str();
}

std::vector<ExpectedRow> read_expected(const std::filesystem::path& path) {
    std::ifstream fin(path);
    if (!fin) throw std::runtime_error("Cannot open CSV: " + path.string());
    std::string line;
    if (!std::getline(fin, line)) throw std::runtime_error("Empty CSV");

    std::vector<ExpectedRow> out;
    while (std::getline(fin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty()) continue;
        std::vector<std::string> cols;
        std::stringstream ss(line);
        std::string item;
        while (std::getline(ss, item, ',')) cols.push_back(item);
        if (cols.size() != 14) {
            throw std::runtime_error("Malformed CSV row");
        }
        ExpectedRow r{};
        r.record_idx = std::stoull(cols[0]);
        r.minlex_hash = cols[1];
        r.clues = static_cast<uint8_t>(std::stoul(cols[2]));
        r.is_minimal = static_cast<uint8_t>(std::stoul(cols[3]));
        r.base_tier = static_cast<uint8_t>(std::stoul(cols[4]));
        r.final_tier = static_cast<uint8_t>(std::stoul(cols[5]));
        r.stalls_t2 = static_cast<uint16_t>(std::stoul(cols[6]));
        r.stalls_t3 = static_cast<uint16_t>(std::stoul(cols[7]));
        r.stalls_t4 = static_cast<uint16_t>(std::stoul(cols[8]));
        r.total_steps = static_cast<uint32_t>(std::stoul(cols[9]));
        r.fill_steps = static_cast<uint32_t>(std::stoul(cols[10]));
        r.elim_steps = static_cast<uint32_t>(std::stoul(cols[11]));
        r.cands_removed = static_cast<uint32_t>(std::stoul(cols[12]));
        r.technique_mask_hex = cols[13];
        out.push_back(std::move(r));
    }
    return out;
}

bool results_equal(const ScoreResult& a, const ScoreResult& b) noexcept {
    return a.invalid == b.invalid &&
           a.solved == b.solved &&
           a.base_tier == b.base_tier &&
           a.final_tier == b.final_tier &&
           a.stalls == b.stalls &&
           a.technique_mask == b.technique_mask &&
           a.fill_steps == b.fill_steps &&
           a.elim_steps == b.elim_steps &&
           a.cands_removed == b.cands_removed;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc < 3) {
            std::cerr << "Usage: test_parity <golden.sdkb> <expected.csv> [max_base_tier=5]\n";
            return 2;
        }
        const std::filesystem::path sdkb_path = argv[1];
        const std::filesystem::path csv_path = argv[2];
        const int max_base_tier = (argc >= 4) ? std::stoi(argv[3]) : 5;

        if (!validate_file(sdkb_path).empty()) {
            std::cerr << "Golden .sdkb failed validate_file\n";
            return 1;
        }

        const auto records = read_records(sdkb_path);
        const auto expected = read_expected(csv_path);
        if (records.size() != 2000 || expected.size() != 2000) {
            std::cerr << "Expected 2000 golden records\n";
            return 1;
        }

        std::vector<std::array<uint8_t, kCells>> grids;
        grids.reserve(records.size());
        for (const auto& rec : records) grids.push_back(rec.cells);

        // Pass 1: Oracle-verified full parity check across all 2,000 puzzles
        ScorerConfig oracle_cfg{};
        oracle_cfg.debug_verify_with_oracle = true;
        const auto oracle_batch = score_batch(grids, oracle_cfg, 0);

        int checked = 0;
        int mismatches = 0;
        uint32_t combined_mask = 0;
        std::array<int, 6> base_hist{};
        std::array<int, 6> final_hist{};

        for (std::size_t i = 0; i < records.size(); ++i) {
            const auto& rec = records[i];
            const auto& exp = expected[i];
            const ScoreResult& res = oracle_batch[i].result;

            if (res.invalid) {
                std::cerr << "Unexpected invalid result at record #" << rec.index << "\n";
                return 1;
            }
            if (res.elim_steps != static_cast<uint32_t>(res.stalls[2] + res.stalls[3] + res.stalls[4])) {
                std::cerr << "elim_steps invariant broken at record #" << rec.index << "\n";
                return 1;
            }

            if (exp.base_tier > max_base_tier) continue;
            ++checked;
            combined_mask |= res.technique_mask;
            if (res.base_tier < 6) ++base_hist[res.base_tier];
            if (res.final_tier < 6) ++final_hist[res.final_tier];

            const std::string got_hash = hex64(rec.minlex_hash);
            const std::string got_mask = hex32(res.technique_mask);
            const bool match =
                (rec.index == exp.record_idx) &&
                (got_hash == exp.minlex_hash) &&
                (rec.clues == exp.clues) &&
                (rec.is_minimal == exp.is_minimal) &&
                (res.base_tier == exp.base_tier) &&
                (res.final_tier == exp.final_tier) &&
                (res.stalls[2] == exp.stalls_t2) &&
                (res.stalls[3] == exp.stalls_t3) &&
                (res.stalls[4] == exp.stalls_t4) &&
                (res.total_steps() == exp.total_steps) &&
                (res.fill_steps == exp.fill_steps) &&
                (res.elim_steps == exp.elim_steps) &&
                (res.cands_removed == exp.cands_removed) &&
                (got_mask == exp.technique_mask_hex);

            if (!match) {
                if (mismatches < 10) {
                    std::cerr << "PARITY MISMATCH at record #" << rec.index << ":\n"
                              << "  expected: base=" << static_cast<int>(exp.base_tier)
                              << " final=" << static_cast<int>(exp.final_tier)
                              << " stalls=(" << exp.stalls_t2 << "," << exp.stalls_t3 << "," << exp.stalls_t4 << ")"
                              << " steps=(" << exp.total_steps << "," << exp.fill_steps << "," << exp.elim_steps << ")"
                              << " cands=" << exp.cands_removed << " mask=" << exp.technique_mask_hex << "\n"
                              << "  actual  : base=" << static_cast<int>(res.base_tier)
                              << " final=" << static_cast<int>(res.final_tier)
                              << " stalls=(" << res.stalls[2] << "," << res.stalls[3] << "," << res.stalls[4] << ")"
                              << " steps=(" << res.total_steps() << "," << res.fill_steps << "," << res.elim_steps << ")"
                              << " cands=" << res.cands_removed << " mask=" << got_mask << "\n";
                }
                ++mismatches;
            }
        }

        if (mismatches != 0) {
            std::cerr << "FAIL: " << mismatches << "/" << checked << " parity mismatches\n";
            return 1;
        }

        if (max_base_tier == 5) {
            if (checked != 2000) {
                std::cerr << "FAIL: expected 2000 records, got " << checked << "\n";
                return 1;
            }
            // Verify exact golden_2000.meta.json histograms
            const std::array<int, 6> exp_base = {0, 350, 558, 615, 420, 57};
            const std::array<int, 6> exp_final = {0, 350, 450, 634, 465, 101};
            if (base_hist != exp_base || final_hist != exp_final) {
                std::cerr << "FAIL: tier histogram mismatch against golden_2000.meta.json\n";
                return 1;
            }
            // Verify all 28 expected bits (0..10, 12..27, 31) triggered in golden_2000
            constexpr std::array<int, 28> expected_bits = {
                0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10,
                12, 13, 14, 15, 16, 17, 18, 19, 20, 21,
                22, 23, 24, 25, 26, 27, 31};
            for (int b : expected_bits) {
                if ((combined_mask & (uint32_t{1} << b)) == 0) {
                    std::cerr << "FAIL: expected technique bit " << b << " was never triggered\n";
                    return 1;
                }
            }
        }

        // Pass 2: Single-threaded pure scoring benchmark
        ScorerConfig bench_cfg{};
        const auto st_t0 = std::chrono::steady_clock::now();
        const auto st_batch = score_batch(grids, bench_cfg, 1);
        const auto st_t1 = std::chrono::steady_clock::now();
        const double st_ms =
            static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(st_t1 - st_t0).count()) /
            1e6;
        const double st_us = (st_ms * 1000.0) / static_cast<double>(grids.size());

        // Pass 3: Multi-threaded pure scoring benchmark + bit-exact agreement with Pass 2
        const unsigned mt_threads = resolve_thread_count(0);
        const auto mt_t0 = std::chrono::steady_clock::now();
        const auto mt_batch = score_batch(grids, bench_cfg, 0);
        const auto mt_t1 = std::chrono::steady_clock::now();
        const double mt_ms =
            static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(mt_t1 - mt_t0).count()) /
            1e6;
        const double mt_eff_us = (mt_ms * 1000.0) / static_cast<double>(grids.size());
        const double mt_tput = (mt_ms > 0.0) ? (static_cast<double>(grids.size()) / (mt_ms / 1000.0)) : 0.0;

        for (std::size_t i = 0; i < grids.size(); ++i) {
            if (!results_equal(st_batch[i].result, mt_batch[i].result) ||
                !results_equal(st_batch[i].result, oracle_batch[i].result)) {
                std::cerr << "FAIL: single- vs multi-threaded mismatch at record #" << i << "\n";
                return 1;
            }
        }

        std::cout << "test_parity: PASS (" << checked << "/" << checked
                  << " exact matches for base_tier<=" << max_base_tier
                  << "; 2000/2000 zero oracle violations; ST=" << std::fixed << std::setprecision(1)
                  << st_us << " us/puzzle, MT(" << mt_threads << "T)=" << mt_eff_us
                  << " us/puzzle eff [" << std::setprecision(0) << mt_tput << " puzzles/s])\n";
        return 0;
    } catch (const std::exception& exc) {
        std::cerr << "test_parity EXCEPTION: " << exc.what() << "\n";
        return 1;
    }
}

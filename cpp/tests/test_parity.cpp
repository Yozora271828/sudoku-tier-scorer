#include <chrono>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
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

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc < 3) {
            std::cerr << "Usage: test_parity <golden.sdkb> <expected.csv> [max_base_tier=3]\n";
            return 2;
        }
        const std::filesystem::path sdkb_path = argv[1];
        const std::filesystem::path csv_path = argv[2];
        const int max_base_tier = (argc >= 4) ? std::stoi(argv[3]) : 3;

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

        // Pass 1: Oracle-verified parity check across all 2,000 puzzles
        ScorerConfig oracle_cfg{};
        oracle_cfg.debug_verify_with_oracle = true;

        int checked = 0;
        int mismatches = 0;
        uint32_t combined_mask_t13 = 0;
        std::vector<std::pair<std::size_t, ScoreResult>> determinism_sample;

        for (std::size_t i = 0; i < records.size(); ++i) {
            const auto& rec = records[i];
            const auto& exp = expected[i];
            const ScoreResult res = score_puzzle(rec.cells, oracle_cfg);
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
            combined_mask_t13 |= res.technique_mask;

            if (exp.base_tier == 3 && determinism_sample.size() < 50) {
                determinism_sample.emplace_back(i, res);
            }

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
        if (max_base_tier == 3 && checked != 1511) {
            std::cerr << "FAIL: expected 1511 base_tier<=3 records, got " << checked << "\n";
            return 1;
        }

        // Verify all 20 Tier 1-3 bits present in golden_2000 base_tier<=3 are exercised
        constexpr std::array<int, 20> expected_t13_bits = {
            0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21};
        for (int b : expected_t13_bits) {
            if ((combined_mask_t13 & (uint32_t{1} << b)) == 0) {
                std::cerr << "FAIL: expected bit " << b << " was never triggered\n";
                return 1;
            }
        }

        // Pass 2: Determinism check on 50 Tier 3 puzzles + pure scoring latency benchmark
        ScorerConfig bench_cfg{};
        for (const auto& [idx, first_res] : determinism_sample) {
            const auto second_res = score_puzzle(records[idx].cells, bench_cfg);
            if (second_res.base_tier != first_res.base_tier ||
                second_res.final_tier != first_res.final_tier ||
                second_res.stalls != first_res.stalls ||
                second_res.technique_mask != first_res.technique_mask ||
                second_res.fill_steps != first_res.fill_steps ||
                second_res.elim_steps != first_res.elim_steps ||
                second_res.cands_removed != first_res.cands_removed) {
                std::cerr << "FAIL: non-determinism at record #" << idx << "\n";
                return 1;
            }
        }

        const auto t0 = std::chrono::steady_clock::now();
        int bench_count = 0;
        for (std::size_t i = 0; i < records.size(); ++i) {
            if (expected[i].base_tier > max_base_tier) continue;
            const auto res = score_puzzle(records[i].cells, bench_cfg);
            if (res.invalid) return 1;
            ++bench_count;
        }
        const auto t1 = std::chrono::steady_clock::now();
        const double total_us =
            static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()) / 1000.0;
        const double mean_us = bench_count ? (total_us / static_cast<double>(bench_count)) : 0.0;

        std::cout << "test_parity: PASS (" << checked << "/" << checked
                  << " exact matches for base_tier<=" << max_base_tier
                  << "; 2000/2000 zero oracle violations; mean "
                  << std::fixed << std::setprecision(1) << mean_us << " us/puzzle)\n";
        return 0;
    } catch (const std::exception& exc) {
        std::cerr << "test_parity EXCEPTION: " << exc.what() << "\n";
        return 1;
    }
}

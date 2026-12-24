#include <array>
#include <cctype>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "scorer/engine.hpp"
#include "storage/sdkb.hpp"

namespace {

using namespace sudoku;

std::string classify_source_mode(uint8_t clues, uint8_t is_minimal) {
    if (is_minimal == 0 && clues >= 32 && clues <= 36) return "Mode B (Easy 32-36)";
    if (is_minimal == 1 && clues <= 21) return "Low-Clue (<=21)";
    if (is_minimal == 1 && clues >= 22 && clues <= 29) return "Mode A (Minimal 22-29)";
    return "Other";
}

std::string format_hex64(uint64_t v) {
    std::ostringstream oss;
    oss << std::hex << std::nouppercase << std::setfill('0') << std::setw(16) << v;
    return oss.str();
}

std::string format_hex32(uint32_t v) {
    std::ostringstream oss;
    oss << std::hex << std::nouppercase << std::setfill('0') << std::setw(8) << v;
    return oss.str();
}

unsigned parse_nonneg_uint(std::string_view raw, std::string_view flag) {
    int v = std::stoi(std::string(raw));
    if (v < 0) {
        throw std::invalid_argument(std::string(flag) + " must be >= 0");
    }
    return static_cast<unsigned>(v);
}

std::array<uint16_t, 6> parse_upgrade_thresh(std::string_view raw) {
    std::array<uint16_t, 6> out = {0, 0, 8, 5, 9, 0};
    std::vector<int> vals;
    std::size_t pos = 0;
    while (pos <= raw.size()) {
        std::size_t comma = raw.find(',', pos);
        std::string_view tok = (comma == std::string_view::npos)
                                   ? raw.substr(pos)
                                   : raw.substr(pos, comma - pos);
        vals.push_back(std::stoi(std::string(tok)));
        if (comma == std::string_view::npos) break;
        pos = comma + 1;
    }
    if (vals.size() != 3) {
        throw std::invalid_argument("--upgrade-thresh requires 3 comma-separated ints (T2,T3,T4)");
    }
    for (int i = 0; i < 3; ++i) {
        if (vals[i] < 1 || vals[i] > 65535) {
            throw std::invalid_argument("--upgrade-thresh values must be in 1..65535");
        }
        out[i + 2] = static_cast<uint16_t>(vals[i]);
    }
    return out;
}

void print_usage() {
    std::cerr
        << "Usage:\n"
        << "  sudoku-scorer info <file.sdkb>\n"
        << "  sudoku-scorer score <input.sdkb|.txt> [options]\n"
        << "      --out <path>              Atomic copy-out .sdkb path\n"
        << "      --in-place                Update .sdkb payload bytes [51..59] in-place\n"
        << "      --csv-out <path>          Companion analytics CSV path\n"
        << "      --threads <N>             Worker thread count (0 = auto, default: 0)\n"
        << "      --verify-oracle           Assert unique-solution oracle on every step\n"
        << "      --hidden-single-first     Scan Hidden Single before Naked Single\n"
        << "      --no-uniqueness           Disable Unique Rectangle / Loop detectors\n"
        << "      --max-aic-depth <N>       Max Tier 4 chain link depth (default: 12)\n"
        << "      --upgrade-thresh T2,T3,T4 Override upgrade thresholds (default: 8,5,9)\n"
        << "      --tech-stats              Print per-technique hit counts\n"
        << "      --trace                   Print Tier 2+ step trace\n"
        << "      --trace-all               Also print Tier 1 placements when --trace is set\n"
        << "  sudoku-scorer verify-parity <golden.sdkb> <expected.csv> [--max-base-tier N] [--threads N] [--verify-oracle]\n";
}

int cmd_info(const std::filesystem::path& path) {
    const SdkbHeader hdr = read_header(path);
    const auto errors = validate_file(path);
    const auto records = read_records(path);

    std::map<uint8_t, uint64_t> clues_hist;
    std::map<uint8_t, uint64_t> minimal_hist;
    std::map<std::string, uint64_t> mode_hist;
    std::map<uint8_t, uint64_t> tier_hist;

    for (const auto& rec : records) {
        ++clues_hist[rec.clues];
        ++minimal_hist[rec.is_minimal];
        ++mode_hist[classify_source_mode(rec.clues, rec.is_minimal)];
        ++tier_hist[rec.payload.difficulty_tier];
    }

    std::cout << "File         : " << path.string() << "\n";
    std::cout << "Size         : " << std::filesystem::file_size(path) << " bytes\n";
    std::cout << "Header       : v" << hdr.version
              << ", dedup_mode=" << (hdr.dedup_mode == 0 ? "Solution (0)" : "Puzzle (1)")
              << ", flags=0x" << std::hex << std::setw(2) << std::setfill('0')
              << static_cast<int>(hdr.flags) << std::dec << std::setfill(' ') << "\n";
    std::cout << "Records      : " << hdr.record_count << "\n";
    std::cout << "Validation   : "
              << (errors.empty() ? "OK" : "FAILED (" + std::to_string(errors.size()) + " errors)")
              << "\n";
    for (std::size_t i = 0; i < errors.size() && i < 10; ++i) {
        std::cout << "  ! " << errors[i] << "\n";
    }

    if (!records.empty()) {
        std::cout << "is_minimal   : 0=" << minimal_hist[0] << ", 1=" << minimal_hist[1] << "\n";
        std::cout << "Clues range  : " << static_cast<int>(clues_hist.begin()->first)
                  << ".." << static_cast<int>(clues_hist.rbegin()->first) << "\n";
        std::cout << "Source modes :\n";
        for (const auto& [k, v] : mode_hist) {
            std::cout << "  " << std::left << std::setw(24) << k << ": " << v << "\n";
        }
        std::cout << "Difficulty tier (byte 51):\n";
        for (const auto& [k, v] : tier_hist) {
            std::string label = (k == 0) ? "unscored" : ("Tier " + std::to_string(k));
            std::cout << "  " << std::left << std::setw(12) << label << ": " << v << "\n";
        }
    }
    return errors.empty() ? 0 : 1;
}

int cmd_score(int argc, char** argv) {
    if (argc < 3) {
        print_usage();
        return 2;
    }

    const std::filesystem::path in_path = argv[2];
    std::filesystem::path out_path;
    std::filesystem::path csv_out_path;
    bool in_place = false;
    bool tech_stats = false;
    bool trace_all = false;
    unsigned requested_threads = 0;
    ScorerConfig cfg{};

    for (int i = 3; i < argc; ++i) {
        std::string_view arg = argv[i];
        if (arg == "--out" && i + 1 < argc) {
            out_path = argv[++i];
        } else if (arg == "--in-place") {
            in_place = true;
        } else if (arg == "--csv-out" && i + 1 < argc) {
            csv_out_path = argv[++i];
        } else if (arg == "--threads" && i + 1 < argc) {
            requested_threads = parse_nonneg_uint(argv[++i], "--threads");
        } else if (arg == "--verify-oracle") {
            cfg.debug_verify_with_oracle = true;
        } else if (arg == "--hidden-single-first") {
            cfg.hidden_single_first = true;
        } else if (arg == "--no-uniqueness") {
            cfg.allow_uniqueness = false;
        } else if (arg == "--max-aic-depth" && i + 1 < argc) {
            unsigned d = parse_nonneg_uint(argv[++i], "--max-aic-depth");
            if (d < 1 || d > 255) {
                throw std::invalid_argument("--max-aic-depth must be in 1..255");
            }
            cfg.max_aic_depth = static_cast<uint8_t>(d);
        } else if (arg == "--upgrade-thresh" && i + 1 < argc) {
            cfg.upgrade_thresh = parse_upgrade_thresh(argv[++i]);
        } else if (arg == "--tech-stats") {
            tech_stats = true;
        } else if (arg == "--trace") {
            cfg.record_trace = true;
        } else if (arg == "--trace-all") {
            trace_all = true;
        } else {
            std::cerr << "Unknown or incomplete argument: " << arg << "\n";
            return 2;
        }
    }

    if (!out_path.empty() && in_place) {
        std::cerr << "Error: --out and --in-place are mutually exclusive.\n";
        return 2;
    }

    std::string ext = in_path.extension().string();
    for (char& ch : ext) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    const bool is_sdkb = (ext == ".sdkb");
    if (!is_sdkb && (!out_path.empty() || in_place)) {
        std::cerr << "Error: --out / --in-place are only supported for .sdkb inputs.\n";
        return 2;
    }

    struct WorkMeta {
        uint64_t idx;
        uint64_t minlex_hash;
        uint8_t clues;
        uint8_t is_minimal;
    };

    std::vector<WorkMeta> metas;
    std::vector<std::array<uint8_t, kCells>> grids;
    if (is_sdkb) {
        auto records = read_records(in_path);
        metas.reserve(records.size());
        grids.reserve(records.size());
        for (const auto& rec : records) {
            metas.push_back({rec.index, rec.minlex_hash, rec.clues, rec.is_minimal});
            grids.push_back(rec.cells);
        }
    } else {
        grids = load_txt(in_path);
        metas.reserve(grids.size());
        for (uint64_t i = 0; i < grids.size(); ++i) {
            uint8_t clues = 0;
            for (uint8_t v : grids[static_cast<std::size_t>(i)]) {
                if (v != 0) ++clues;
            }
            metas.push_back({i, 0, clues, 0});
        }
    }

    const unsigned used_threads = resolve_thread_count(requested_threads);
    const auto wall_t0 = std::chrono::steady_clock::now();
    const auto batch = score_batch(grids, cfg, requested_threads);
    const auto wall_t1 = std::chrono::steady_clock::now();
    const double wall_ms =
        static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(wall_t1 - wall_t0).count()) /
        1e6;

    std::ofstream csv_out;
    if (!csv_out_path.empty()) {
        if (csv_out_path.has_parent_path()) {
            std::filesystem::create_directories(csv_out_path.parent_path());
        }
        csv_out.open(csv_out_path, std::ios::binary | std::ios::trunc);
        if (!csv_out) {
            std::cerr << "Error: failed to open CSV output: " << csv_out_path.string() << "\n";
            return 1;
        }
        csv_out << "record_idx,minlex_hash,clues,is_minimal,base_tier,final_tier,"
                   "stalls_t2,stalls_t3,stalls_t4,total_steps,fill_steps,elim_steps,"
                   "cands_removed,technique_mask_hex,elapsed_us\n";
    }

    std::array<uint64_t, 6> base_hist{};
    std::array<uint64_t, 6> final_hist{};
    std::array<uint64_t, 32> tech_hits{};
    std::vector<Payload> out_payloads;
    out_payloads.reserve(grids.size());
    std::vector<std::pair<uint64_t, Payload>> inplace_updates;
    if (in_place) inplace_updates.reserve(grids.size());

    uint64_t invalid_count = 0;
    uint64_t total_cpu_us = 0;

    for (std::size_t i = 0; i < grids.size(); ++i) {
        const auto& meta = metas[i];
        const auto& res = batch[i].result;
        const uint64_t elapsed_us = batch[i].elapsed_us;
        total_cpu_us += elapsed_us;

        if (res.invalid) ++invalid_count;
        if (res.base_tier < 6) ++base_hist[res.base_tier];
        if (res.final_tier < 6) ++final_hist[res.final_tier];
        for (Tech t : ALL_TECHS) {
            if (res.technique_mask & tech_bit(t)) {
                ++tech_hits[static_cast<uint8_t>(t)];
            }
        }

        const Payload pl = res.payload();
        out_payloads.push_back(pl);
        if (in_place) inplace_updates.emplace_back(meta.idx, pl);

        if (csv_out) {
            csv_out << meta.idx << ',' << format_hex64(meta.minlex_hash) << ','
                    << static_cast<int>(meta.clues) << ',' << static_cast<int>(meta.is_minimal) << ','
                    << static_cast<int>(res.base_tier) << ',' << static_cast<int>(res.final_tier) << ','
                    << res.stalls[2] << ',' << res.stalls[3] << ',' << res.stalls[4] << ','
                    << res.total_steps() << ',' << res.fill_steps << ',' << res.elim_steps << ','
                    << res.cands_removed << ',' << format_hex32(res.technique_mask) << ','
                    << elapsed_us << '\n';
        }

        if (cfg.record_trace) {
            std::cout << "=== Record #" << meta.idx << " (clues=" << static_cast<int>(meta.clues)
                      << ", base=T" << static_cast<int>(res.base_tier)
                      << ", final=T" << static_cast<int>(res.final_tier)
                      << ", stalls=(" << res.stalls[2] << "," << res.stalls[3] << ","
                      << res.stalls[4] << "), mask=0x" << format_hex32(res.technique_mask)
                      << ") ===\n";
            for (std::size_t s = 0; s < res.trace.size(); ++s) {
                const auto& entry = res.trace[s];
                if (entry.step.tier > 1 || trace_all) {
                    std::cout << "  [" << std::setw(2) << std::setfill('0') << (s + 1)
                              << std::setfill(' ') << "] T" << static_cast<int>(entry.step.tier)
                              << " " << tech_name(entry.step.tech) << ": " << entry.detail << "\n";
                }
            }
        }
    }

    if (is_sdkb && !out_path.empty()) {
        write_copy_out_atomic(in_path, out_path, out_payloads);
    } else if (is_sdkb && in_place) {
        write_payloads_inplace(in_path, inplace_updates);
    }

    const double mean_cpu_us = grids.empty()
                                   ? 0.0
                                   : static_cast<double>(total_cpu_us) / static_cast<double>(grids.size());
    const double eff_wall_us = grids.empty()
                                   ? 0.0
                                   : (wall_ms * 1000.0) / static_cast<double>(grids.size());
    const double throughput = (wall_ms > 0.0) ? (static_cast<double>(grids.size()) / (wall_ms / 1000.0)) : 0.0;

    std::cout << "Scored       : " << grids.size() << " puzzles from " << in_path.string() << "\n";
    std::cout << "Threads      : " << used_threads << "\n";
    std::cout << "Oracle mode  : " << (cfg.debug_verify_with_oracle ? "ON (0 failures)" : "OFF") << "\n";
    std::cout << "Invalid      : " << invalid_count << "\n";
    std::cout << "Wall time    : " << std::fixed << std::setprecision(1) << wall_ms << " ms ("
              << eff_wall_us << " us/puzzle eff, " << std::setprecision(0) << throughput
              << " puzzles/s)\n";
    std::cout << "Mean CPU     : " << std::fixed << std::setprecision(1) << mean_cpu_us << " us/puzzle\n";
    std::cout << "Base tier    : {";
    bool first = true;
    for (int t = 0; t <= 5; ++t) {
        if (base_hist[t] > 0) {
            if (!first) std::cout << ", ";
            first = false;
            std::cout << t << ": " << base_hist[t];
        }
    }
    std::cout << "}\n";
    std::cout << "Final tier   : {";
    first = true;
    for (int t = 0; t <= 5; ++t) {
        if (final_hist[t] > 0) {
            if (!first) std::cout << ", ";
            first = false;
            std::cout << t << ": " << final_hist[t];
        }
    }
    std::cout << "}\n";

    if (tech_stats) {
        std::cout << "Technique hits (puzzles triggering bit):\n";
        for (Tech t : ALL_TECHS) {
            uint8_t bit = static_cast<uint8_t>(t);
            uint64_t cnt = tech_hits[bit];
            if (cnt > 0 || (bit >= 9 && bit <= 27) || bit == 31) {
                std::cout << "  bit " << std::setw(2) << static_cast<int>(bit) << " "
                          << std::left << std::setw(22) << tech_name(t) << std::right
                          << ": " << cnt << "\n";
            }
        }
    }

    if (!csv_out_path.empty()) std::cout << "CSV written  : " << csv_out_path.string() << "\n";
    if (!out_path.empty()) std::cout << "SDKB written : " << out_path.string() << "\n";
    else if (in_place) std::cout << "SDKB updated : " << in_path.string() << " (in-place)\n";
    return 0;
}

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

std::vector<ExpectedRow> load_expected_csv(const std::filesystem::path& path) {
    std::ifstream fin(path);
    if (!fin) throw std::runtime_error("Failed to open expected CSV: " + path.string());
    std::string header;
    if (!std::getline(fin, header)) throw std::runtime_error("Empty expected CSV");

    std::vector<ExpectedRow> rows;
    std::string line;
    while (std::getline(fin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty()) continue;
        std::vector<std::string> cols;
        std::stringstream ss(line);
        std::string item;
        while (std::getline(ss, item, ',')) cols.push_back(item);
        if (cols.size() != 14) {
            throw std::runtime_error("Expected 14 CSV columns, got " + std::to_string(cols.size()));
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
        rows.push_back(std::move(r));
    }
    return rows;
}

int cmd_verify_parity(int argc, char** argv) {
    if (argc < 4) {
        print_usage();
        return 2;
    }
    const std::filesystem::path sdkb_path = argv[2];
    const std::filesystem::path csv_path = argv[3];
    int max_base_tier = 5;
    unsigned requested_threads = 0;
    bool verify_oracle = false;

    for (int i = 4; i < argc; ++i) {
        std::string_view arg = argv[i];
        if (arg == "--max-base-tier" && i + 1 < argc) {
            max_base_tier = std::stoi(argv[++i]);
        } else if (arg == "--threads" && i + 1 < argc) {
            requested_threads = parse_nonneg_uint(argv[++i], "--threads");
        } else if (arg == "--verify-oracle") {
            verify_oracle = true;
        } else {
            std::cerr << "Unknown argument: " << arg << "\n";
            return 2;
        }
    }

    const auto records = read_records(sdkb_path);
    const auto expected = load_expected_csv(csv_path);
    if (records.size() != expected.size()) {
        std::cerr << "Record count mismatch: sdkb=" << records.size()
                  << " csv=" << expected.size() << "\n";
        return 1;
    }

    std::vector<std::array<uint8_t, kCells>> grids;
    grids.reserve(records.size());
    for (const auto& rec : records) grids.push_back(rec.cells);

    ScorerConfig cfg{};
    cfg.debug_verify_with_oracle = verify_oracle;

    const unsigned used_threads = resolve_thread_count(requested_threads);
    const auto wall_t0 = std::chrono::steady_clock::now();
    const auto batch = score_batch(grids, cfg, requested_threads);
    const auto wall_t1 = std::chrono::steady_clock::now();
    const double wall_ms =
        static_cast<double>(std::chrono::duration_cast<std::chrono::nanoseconds>(wall_t1 - wall_t0).count()) /
        1e6;

    uint64_t checked = 0;
    uint64_t mismatches = 0;
    uint64_t total_cpu_checked_us = 0;
    uint64_t total_cpu_all_us = 0;

    for (std::size_t i = 0; i < records.size(); ++i) {
        const auto& rec = records[i];
        const auto& exp = expected[i];
        const auto& res = batch[i].result;
        total_cpu_all_us += batch[i].elapsed_us;

        if (exp.base_tier > max_base_tier) continue;
        ++checked;
        total_cpu_checked_us += batch[i].elapsed_us;

        const std::string got_hash = format_hex64(rec.minlex_hash);
        const std::string got_mask = format_hex32(res.technique_mask);
        const bool match =
            (!res.invalid) &&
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
                std::cerr << "MISMATCH record #" << rec.index << ":\n"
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

    const double mean_checked_us =
        checked ? (static_cast<double>(total_cpu_checked_us) / static_cast<double>(checked)) : 0.0;
    const double mean_all_us =
        records.empty() ? 0.0 : (static_cast<double>(total_cpu_all_us) / static_cast<double>(records.size()));
    const double eff_wall_us =
        records.empty() ? 0.0 : ((wall_ms * 1000.0) / static_cast<double>(records.size()));
    const double throughput =
        (wall_ms > 0.0) ? (static_cast<double>(records.size()) / (wall_ms / 1000.0)) : 0.0;

    std::cout << "Parity check : " << (checked - mismatches) << "/" << checked
              << " exact matches (max_base_tier=" << max_base_tier << ")\n";
    std::cout << "Threads      : " << used_threads << "\n";
    std::cout << "Oracle check : "
              << (verify_oracle ? "PASS (" + std::to_string(records.size()) + "/" +
                                      std::to_string(records.size()) + " zero violations)"
                                : "OFF")
              << "\n";
    std::cout << "Wall time    : " << std::fixed << std::setprecision(1) << wall_ms << " ms ("
              << eff_wall_us << " us/puzzle eff, " << std::setprecision(0) << throughput
              << " puzzles/s)\n";
    std::cout << "Mean CPU     : " << std::fixed << std::setprecision(1) << mean_checked_us
              << " us/puzzle (checked), " << mean_all_us << " us/puzzle (all " << records.size() << ")\n";
    return mismatches == 0 ? 0 : 1;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc < 2) {
            print_usage();
            return 2;
        }
        const std::string_view cmd = argv[1];
        if (cmd == "info" && argc == 3) {
            return cmd_info(argv[2]);
        }
        if (cmd == "score") {
            return cmd_score(argc, argv);
        }
        if (cmd == "verify-parity") {
            return cmd_verify_parity(argc, argv);
        }
        print_usage();
        return 2;
    } catch (const std::exception& exc) {
        std::cerr << "Fatal error: " << exc.what() << "\n";
        return 1;
    }
}

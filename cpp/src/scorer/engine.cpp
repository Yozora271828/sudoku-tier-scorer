#include "scorer/engine.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <exception>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>

#include "core/board.hpp"
#include "core/solver.hpp"
#include "scorer/tier1.hpp"
#include "scorer/tier2.hpp"
#include "scorer/tier3.hpp"
#include "scorer/tier4.hpp"

namespace sudoku {
namespace {

void oracle_check(
    const Board& board,
    const Step& step,
    const std::array<uint8_t, kCells>& solution,
    const std::string& detail) {
    if (step.placements.empty() && step.eliminations.empty()) {
        throw OracleViolationError(
            std::string("No-op step emitted by ") + std::string(tech_name(step.tech)) + ": " + detail);
    }

    for (const auto [cell, digit] : step.placements) {
        if (board.values[cell] != 0) {
            throw OracleViolationError(
                std::string(tech_name(step.tech)) + " tried to place " + std::to_string(digit) +
                " into non-empty " + cell_name(cell) + ": " + detail);
        }
        if ((board.cands[cell] & BIT[digit]) == 0) {
            throw OracleViolationError(
                std::string(tech_name(step.tech)) + " tried to place non-candidate " +
                std::to_string(digit) + " in " + cell_name(cell) + ": " + detail);
        }
        if (solution[cell] != digit) {
            throw OracleViolationError(
                "Wrong placement by " + std::string(tech_name(step.tech)) + " at " +
                cell_name(cell) + ": placed " + std::to_string(digit) + ", solution is " +
                std::to_string(solution[cell]) + " (" + detail + ")");
        }
    }

    for (const auto [cell, digit] : step.eliminations) {
        if (board.values[cell] != 0) {
            throw OracleViolationError(
                std::string(tech_name(step.tech)) + " eliminated from filled " + cell_name(cell) +
                ": " + detail);
        }
        if ((board.cands[cell] & BIT[digit]) == 0) {
            throw OracleViolationError(
                std::string(tech_name(step.tech)) + " eliminated absent candidate " +
                std::to_string(digit) + " at " + cell_name(cell) + ": " + detail);
        }
        if (solution[cell] == digit) {
            throw OracleViolationError(
                "False elimination by " + std::string(tech_name(step.tech)) + " at " +
                cell_name(cell) + ": removed true solution digit " + std::to_string(digit) +
                " (" + detail + ")");
        }
    }
}

bool apply_step(Board& board, const Step& step, uint32_t& removed_out) noexcept {
    bool ok = true;
    for (const auto [cell, digit] : step.placements) {
        if (!board.place(cell, digit)) ok = false;
    }
    uint32_t removed = 0;
    for (const auto [cell, digit] : step.eliminations) {
        if (board.eliminate(cell, digit)) ++removed;
    }
    if (board.has_contradiction()) ok = false;
    removed_out = removed;
    return ok;
}

ScoreResult make_invalid_result() noexcept {
    ScoreResult res{};
    res.invalid = true;
    return res;
}

Tier4Workspace& thread_local_workspace() {
    thread_local std::unique_ptr<Tier4Workspace> tls_ws;
    if (!tls_ws) {
        tls_ws = std::make_unique<Tier4Workspace>();
    }
    return *tls_ws;
}

}  // namespace

ScoreResult score_puzzle(
    std::span<const uint8_t, kCells> grid,
    const ScorerConfig& config,
    Tier4Workspace& ws,
    const std::array<uint8_t, kCells>* solution) {
#ifdef SCORER_DEBUG_ORACLE
    const bool use_oracle = true;
#else
    const bool use_oracle = config.debug_verify_with_oracle;
#endif

    Board board{};
    if (!Board::from_grid(grid, board)) {
        if (use_oracle) {
            throw InvalidPuzzleError("Conflicting or out-of-range clue in input grid");
        }
        return make_invalid_result();
    }

    std::array<uint8_t, kCells> oracle_sol{};
    const std::array<uint8_t, kCells>* sol_ptr = nullptr;
    if (use_oracle) {
        if (solution != nullptr) {
            sol_ptr = solution;
        } else {
            if (!solve_unique(grid, oracle_sol)) {
                throw InvalidPuzzleError(
                    "Puzzle has 0 or >=2 solutions; unique solution required in oracle mode");
            }
            sol_ptr = &oracle_sol;
        }
    }

    ScoreResult res{};
    res.base_tier = 1;

    Step step{};
    std::string detail;
    std::string* detail_ptr = config.record_trace ? &detail : nullptr;

    while (board.empty_cells > 0) {
        if (detail_ptr != nullptr) detail.clear();

        bool found = find_tier1(board, config, step, detail_ptr);
        if (!found) found = find_tier2(board, step, detail_ptr);
        if (!found) found = find_tier3(board, config, step, detail_ptr);
        if (!found) found = find_tier4(board, config, ws, step, detail_ptr);

        if (!found) {
            res.base_tier = 5;
            res.stalls[5] = 1;
            res.technique_mask |= tech_bit(Tech::TIER5_CUTOFF);
            break;
        }

        if (sol_ptr != nullptr) {
            oracle_check(board, step, *sol_ptr, detail);
        }

        uint32_t removed = 0;
        const bool ok = apply_step(board, step, removed);
        if (!ok) {
            if (use_oracle) {
                throw OracleViolationError(
                    "Board contradiction after " + std::string(tech_name(step.tech)) +
                    (detail.empty() ? "" : ": " + detail));
            }
            return make_invalid_result();
        }

        res.technique_mask |= tech_bit(step.tech);
        if (config.record_trace) {
            res.trace.push_back(TraceEntry{step, detail});
        }

        if (step.tier == 1) {
            ++res.fill_steps;
        } else {
            // Slow-path steps (including Tier 4 self-confirming placements) always record under
            // stalls[tier] and elim_steps (never fill_steps), preserving elim_steps == sum(stalls[2..4]).
            ++res.stalls[step.tier];
            ++res.elim_steps;
            res.cands_removed += removed;
            if (step.tier > res.base_tier) {
                res.base_tier = step.tier;
            }
        }
    }

    res.solved = (board.empty_cells == 0);
    if (sol_ptr != nullptr && res.solved) {
        if (board.values != *sol_ptr) {
            throw OracleViolationError("Solved grid does not match unique oracle solution");
        }
    }

    res.final_tier = apply_upgrade(res.base_tier, res.stalls, config.upgrade_thresh);
    return res;
}

ScoreResult score_puzzle(
    std::span<const uint8_t, kCells> grid,
    const ScorerConfig& config,
    const std::array<uint8_t, kCells>* solution) {
    return score_puzzle(grid, config, thread_local_workspace(), solution);
}

unsigned resolve_thread_count(unsigned requested_threads) noexcept {
    if (requested_threads > 0) return requested_threads;
    const unsigned hc = std::thread::hardware_concurrency();
    return hc > 0 ? hc : 1u;
}

std::vector<BatchScoreItem> score_batch(
    std::span<const std::array<uint8_t, kCells>> grids,
    const ScorerConfig& config,
    unsigned requested_threads) {
    const std::size_t n = grids.size();
    std::vector<BatchScoreItem> results(n);
    if (n == 0) return results;

    const unsigned n_threads = resolve_thread_count(requested_threads);
    if (n_threads <= 1 || n <= 1) {
        auto ws = std::make_unique<Tier4Workspace>();
        for (std::size_t i = 0; i < n; ++i) {
            const auto t0 = std::chrono::steady_clock::now();
            BatchScoreItem local{};
            local.result = score_puzzle(grids[i], config, *ws);
            const auto t1 = std::chrono::steady_clock::now();
            local.elapsed_us = static_cast<uint64_t>(
                std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count());
            results[i] = std::move(local);
        }
        return results;
    }

    const std::size_t num_workers = std::min<std::size_t>(n_threads, n);
    const std::size_t chunk = std::clamp<std::size_t>(n / (num_workers * 16), 1, 16);

    std::atomic<std::size_t> next_idx{0};
    std::atomic<bool> cancel{false};
    std::mutex exc_mtx;
    std::exception_ptr first_exc = nullptr;

    std::vector<std::thread> workers;
    workers.reserve(num_workers);

    for (std::size_t w = 0; w < num_workers; ++w) {
        workers.emplace_back([&]() {
            try {
                auto ws = std::make_unique<Tier4Workspace>();
                while (!cancel.load(std::memory_order_relaxed)) {
                    const std::size_t start = next_idx.fetch_add(chunk, std::memory_order_relaxed);
                    if (start >= n) break;
                    const std::size_t end = std::min(start + chunk, n);
                    for (std::size_t i = start; i < end; ++i) {
                        if (cancel.load(std::memory_order_relaxed)) return;
                        const auto t0 = std::chrono::steady_clock::now();
                        BatchScoreItem local{};
                        local.result = score_puzzle(grids[i], config, *ws);
                        const auto t1 = std::chrono::steady_clock::now();
                        local.elapsed_us = static_cast<uint64_t>(
                            std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count());
                        results[i] = std::move(local);
                    }
                }
            } catch (...) {
                {
                    std::lock_guard<std::mutex> lock(exc_mtx);
                    if (!first_exc) first_exc = std::current_exception();
                }
                cancel.store(true, std::memory_order_relaxed);
            }
        });
    }

    for (auto& th : workers) {
        if (th.joinable()) th.join();
    }

    if (first_exc) {
        std::rethrow_exception(first_exc);
    }

    return results;
}

}  // namespace sudoku

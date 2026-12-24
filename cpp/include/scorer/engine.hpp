#pragma once

#include <array>
#include <cstdint>
#include <span>
#include <vector>

#include "core/tables.hpp"
#include "scorer/types.hpp"

namespace sudoku {

struct Tier4Workspace;

/// Apply Design.md §3.2 stall-count upgrade guardrails.
constexpr uint8_t apply_upgrade(
    uint8_t base_tier,
    const std::array<uint16_t, 6>& stalls,
    const std::array<uint16_t, 6>& upgrade_thresh) noexcept {
    if (base_tier >= 2 && base_tier <= 4 && stalls[base_tier] >= upgrade_thresh[base_tier]) {
        return static_cast<uint8_t>(base_tier < 5 ? base_tier + 1 : 5);
    }
    return base_tier;
}

/// Score an 81-cell puzzle using the Greedy Reset Loop (Design.md §2.2) with an explicit workspace.
/// If `solution` is non-null in oracle mode, uses it directly instead of re-solving.
ScoreResult score_puzzle(
    std::span<const uint8_t, kCells> grid,
    const ScorerConfig& config,
    Tier4Workspace& ws,
    const std::array<uint8_t, kCells>* solution = nullptr);

/// Convenience overload using a reusable thread-local Tier4Workspace.
ScoreResult score_puzzle(
    std::span<const uint8_t, kCells> grid,
    const ScorerConfig& config = ScorerConfig{},
    const std::array<uint8_t, kCells>* solution = nullptr);

struct BatchScoreItem {
    ScoreResult result{};
    uint64_t elapsed_us = 0;
};

/// Resolve threads == 0 to std::thread::hardware_concurrency() (clamped to >= 1).
unsigned resolve_thread_count(unsigned requested_threads) noexcept;

/// Score a batch of 81-cell puzzles in parallel using lock-free atomic chunk stealing.
/// Output vector has exact length grids.size() in identical index order (deterministic).
/// Re-throws the first worker exception cleanly if oracle mode detects a violation.
std::vector<BatchScoreItem> score_batch(
    std::span<const std::array<uint8_t, kCells>> grids,
    const ScorerConfig& config = ScorerConfig{},
    unsigned requested_threads = 0);

}  // namespace sudoku

#pragma once

#include <array>
#include <cstdint>
#include <span>

#include "core/tables.hpp"
#include "scorer/types.hpp"

namespace sudoku {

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

/// Score an 81-cell puzzle using the Greedy Reset Loop (Design.md §2.2).
/// If `solution` is non-null in oracle mode, uses it directly instead of re-solving.
ScoreResult score_puzzle(
    std::span<const uint8_t, kCells> grid,
    const ScorerConfig& config = ScorerConfig{},
    const std::array<uint8_t, kCells>* solution = nullptr);

}  // namespace sudoku

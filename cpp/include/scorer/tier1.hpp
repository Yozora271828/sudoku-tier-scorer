#pragma once

#include <string>

#include "core/board.hpp"
#include "scorer/types.hpp"

namespace sudoku {

bool find_full_house(const Board& board, Step& out, std::string* detail = nullptr);
bool find_naked_single(const Board& board, Step& out, std::string* detail = nullptr);
bool find_hidden_single(const Board& board, Step& out, std::string* detail = nullptr);

/// Scan Tier 1 detectors in canonical order (respecting config.hidden_single_first).
bool find_tier1(
    const Board& board,
    const ScorerConfig& cfg,
    Step& out,
    std::string* detail = nullptr);

}  // namespace sudoku

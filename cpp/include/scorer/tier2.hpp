#pragma once

#include <string>

#include "core/board.hpp"
#include "scorer/types.hpp"

namespace sudoku {

bool find_pointing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_box_line(const Board& board, Step& out, std::string* detail = nullptr);

/// Single-unit Naked Subset for k in {2, 3, 4} (k=2,3 => Tier 2; k=4 => Tier 3 NAKED_QUAD).
bool find_naked_subset(const Board& board, int k, Step& out, std::string* detail = nullptr);

/// Single-unit Hidden Subset for k in {2, 3, 4} (k=2,3 => Tier 2; k=4 => Tier 3 HIDDEN_QUAD).
bool find_hidden_subset(const Board& board, int k, Step& out, std::string* detail = nullptr);

/// Scan Tier 2 detectors in canonical order:
/// Pointing -> Box/Line -> Naked Pair -> Hidden Pair -> Naked Triple -> Hidden Triple.
bool find_tier2(const Board& board, Step& out, std::string* detail = nullptr);

}  // namespace sudoku

#pragma once

#include <string>

#include "core/board.hpp"
#include "scorer/types.hpp"

namespace sudoku {

bool find_x_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_skyscraper(const Board& board, Step& out, std::string* detail = nullptr);
bool find_two_string_kite(const Board& board, Step& out, std::string* detail = nullptr);
bool find_empty_rectangle(const Board& board, Step& out, std::string* detail = nullptr);
bool find_xy_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_w_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_xyz_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_swordfish(const Board& board, Step& out, std::string* detail = nullptr);
bool find_finned_x_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_finned_swordfish(const Board& board, Step& out, std::string* detail = nullptr);
bool find_jellyfish(const Board& board, Step& out, std::string* detail = nullptr);
bool find_bug_plus_one(const Board& board, Step& out, std::string* detail = nullptr);
bool find_unique_rectangle(const Board& board, Step& out, std::string* detail = nullptr);
bool find_wxyz_wing(const Board& board, Step& out, std::string* detail = nullptr);
bool find_naked_quad(const Board& board, Step& out, std::string* detail = nullptr);
bool find_hidden_quad(const Board& board, Step& out, std::string* detail = nullptr);

/// Scan Tier 3 detectors in the finalized human-cognitive SCAN_ORDER (Design.md §4).
bool find_tier3(
    const Board& board,
    const ScorerConfig& cfg,
    Step& out,
    std::string* detail = nullptr);

}  // namespace sudoku

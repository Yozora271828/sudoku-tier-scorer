#include "scorer/tier1.hpp"

#include "core/cell_mask.hpp"
#include "core/tables.hpp"

namespace sudoku {

bool find_full_house(const Board& board, Step& out, std::string* detail) {
    for (uint8_t u = 0; u < kUnits; ++u) {
        int empty_cell = -1;
        int empty_count = 0;
        for (uint8_t c : UNITS[u]) {
            if (board.values[c] == 0) {
                empty_cell = c;
                ++empty_count;
                if (empty_count > 1) break;
            }
        }
        if (empty_count == 1) {
            const uint16_t mask = board.cands[empty_cell];
            if (popcount9(mask) == 1) {
                const uint8_t d = lsb_digit(mask);
                out.reset(Tech::FULL_HOUSE, 1);
                out.placements.push_back({static_cast<uint8_t>(empty_cell), d});
                if (detail != nullptr) {
                    *detail = "Full House " + unit_name(u) + ": " +
                              cell_name(static_cast<uint8_t>(empty_cell)) + "=" + std::to_string(d);
                }
                return true;
            }
        }
    }
    return false;
}

bool find_naked_single(const Board& board, Step& out, std::string* detail) {
    for (uint8_t c = 0; c < kCells; ++c) {
        if (board.values[c] == 0) {
            const uint16_t mask = board.cands[c];
            if (popcount9(mask) == 1) {
                const uint8_t d = lsb_digit(mask);
                out.reset(Tech::NAKED_SINGLE, 1);
                out.placements.push_back({c, d});
                if (detail != nullptr) {
                    *detail = "Naked Single: " + cell_name(c) + "=" + std::to_string(d);
                }
                return true;
            }
        }
    }
    return false;
}

bool find_hidden_single(const Board& board, Step& out, std::string* detail) {
    for (uint8_t u = 0; u < kUnits; ++u) {
        const auto& unit = UNITS[u];
        uint16_t placed_mask = 0;
        for (uint8_t c : unit) {
            uint8_t v = board.values[c];
            if (v != 0) placed_mask |= BIT[v];
        }
        for (uint8_t d = 1; d <= 9; ++d) {
            const uint16_t bit = BIT[d];
            if (placed_mask & bit) continue;
            int target = -1;
            int cnt = 0;
            for (uint8_t c : unit) {
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    target = c;
                    ++cnt;
                    if (cnt > 1) break;
                }
            }
            if (cnt == 1) {
                out.reset(Tech::HIDDEN_SINGLE, 1);
                out.placements.push_back({static_cast<uint8_t>(target), d});
                if (detail != nullptr) {
                    *detail = "Hidden Single " + unit_name(u) + ": " +
                              cell_name(static_cast<uint8_t>(target)) + "=" + std::to_string(d);
                }
                return true;
            }
        }
    }
    return false;
}

bool find_tier1(
    const Board& board,
    const ScorerConfig& cfg,
    Step& out,
    std::string* detail) {
    if (find_full_house(board, out, detail)) return true;
    if (cfg.hidden_single_first) {
        if (find_hidden_single(board, out, detail)) return true;
        return find_naked_single(board, out, detail);
    }
    if (find_naked_single(board, out, detail)) return true;
    return find_hidden_single(board, out, detail);
}

}  // namespace sudoku

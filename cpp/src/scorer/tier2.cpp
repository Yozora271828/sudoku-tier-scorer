#include "scorer/tier2.hpp"

#include <array>

#include "core/cell_mask.hpp"
#include "core/tables.hpp"

namespace sudoku {
namespace {

std::string join_cells(const uint8_t* cells, int n) {
    std::string s;
    for (int i = 0; i < n; ++i) {
        if (i > 0) s += ',';
        s += cell_name(cells[i]);
    }
    return s;
}

std::string join_digits_mask(uint16_t mask) {
    std::string s;
    bool first = true;
    for_each_digit(mask, [&](uint8_t d) {
        if (!first) s += ',';
        first = false;
        s += std::to_string(d);
    });
    return s;
}

template <int K>
bool find_naked_subset_impl(
    const Board& board,
    Tech tech,
    uint8_t tier,
    const char* label,
    Step& out,
    std::string* detail) {
    for (uint8_t u = 0; u < kUnits; ++u) {
        const auto& unit = UNITS[u];
        std::array<uint8_t, 9> empty_cells{};
        int n_empty = 0;
        std::array<uint8_t, 9> eligible{};
        int n_elig = 0;

        for (uint8_t c : unit) {
            if (board.values[c] == 0) {
                empty_cells[n_empty++] = c;
                int pc = popcount9(board.cands[c]);
                if (pc >= 2 && pc <= K) {
                    eligible[n_elig++] = c;
                }
            }
        }
        if (n_empty <= K || n_elig < K) continue;

        auto try_comb = [&](const std::array<uint8_t, K>& comb) -> bool {
            uint16_t union_mask = 0;
            for (int t = 0; t < K; ++t) union_mask |= board.cands[comb[t]];
            if (popcount9(union_mask) != K) return false;

            out.reset(tech, tier);
            for (int e = 0; e < n_empty; ++e) {
                uint8_t other = empty_cells[e];
                bool in_comb = false;
                for (int t = 0; t < K; ++t) {
                    if (comb[t] == other) {
                        in_comb = true;
                        break;
                    }
                }
                if (in_comb) continue;
                uint16_t overlap = static_cast<uint16_t>(board.cands[other] & union_mask);
                if (overlap != 0) {
                    for_each_digit(overlap, [&](uint8_t d) {
                        out.eliminations.push_back({other, d});
                    });
                }
            }
            if (!out.eliminations.empty()) {
                if (detail != nullptr) {
                    *detail = std::string("Naked ") + label + " {" + join_digits_mask(union_mask) +
                              "} in " + unit_name(u) + " (" + join_cells(comb.data(), K) + ")";
                }
                return true;
            }
            return false;
        };

        if constexpr (K == 2) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    if (try_comb({eligible[i], eligible[j]})) return true;
                }
            }
        } else if constexpr (K == 3) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    for (int l = j + 1; l < n_elig; ++l) {
                        if (try_comb({eligible[i], eligible[j], eligible[l]})) return true;
                    }
                }
            }
        } else if constexpr (K == 4) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    for (int l = j + 1; l < n_elig; ++l) {
                        for (int m = l + 1; m < n_elig; ++m) {
                            if (try_comb({eligible[i], eligible[j], eligible[l], eligible[m]})) {
                                return true;
                            }
                        }
                    }
                }
            }
        }
    }
    return false;
}

template <int K>
bool find_hidden_subset_impl(
    const Board& board,
    Tech tech,
    uint8_t tier,
    const char* label,
    Step& out,
    std::string* detail) {
    for (uint8_t u = 0; u < kUnits; ++u) {
        const auto& unit = UNITS[u];
        std::array<uint16_t, 10> pos_mask{};
        std::array<uint8_t, 9> elig_digits{};
        int n_elig = 0;

        for (uint8_t d = 1; d <= 9; ++d) {
            const uint16_t bit = BIT[d];
            uint16_t pm = 0;
            for (int idx = 0; idx < 9; ++idx) {
                uint8_t c = unit[idx];
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    pm |= static_cast<uint16_t>(1u << idx);
                }
            }
            int cnt = popcount9(pm);
            if (cnt >= 2 && cnt <= K) {
                pos_mask[d] = pm;
                elig_digits[n_elig++] = d;
            }
        }
        if (n_elig < K) continue;

        auto try_dcomb = [&](const std::array<uint8_t, K>& dcomb) -> bool {
            uint16_t cell_pos_union = 0;
            uint16_t keep_mask = 0;
            for (int t = 0; t < K; ++t) {
                cell_pos_union |= pos_mask[dcomb[t]];
                keep_mask |= BIT[dcomb[t]];
            }
            if (popcount9(cell_pos_union) != K) return false;

            const uint16_t strip_mask = static_cast<uint16_t>(kAllCands ^ keep_mask);
            out.reset(tech, tier);
            std::array<uint8_t, K> ordered_cells{};
            int oc = 0;
            // UNITS[u] is strictly ascending, so iterating unit-position bits yields sorted cells.
            unsigned m = cell_pos_union;
            while (m != 0) {
                int idx = std::countr_zero(m);
                m &= (m - 1);
                uint8_t c = unit[idx];
                ordered_cells[oc++] = c;
                uint16_t extra = static_cast<uint16_t>(board.cands[c] & strip_mask);
                if (extra != 0) {
                    for_each_digit(extra, [&](uint8_t ed) {
                        out.eliminations.push_back({c, ed});
                    });
                }
            }
            if (!out.eliminations.empty()) {
                if (detail != nullptr) {
                    *detail = std::string("Hidden ") + label + " {" + join_digits_mask(keep_mask) +
                              "} in " + unit_name(u) + " (" + join_cells(ordered_cells.data(), K) + ")";
                }
                return true;
            }
            return false;
        };

        if constexpr (K == 2) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    if (try_dcomb({elig_digits[i], elig_digits[j]})) return true;
                }
            }
        } else if constexpr (K == 3) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    for (int l = j + 1; l < n_elig; ++l) {
                        if (try_dcomb({elig_digits[i], elig_digits[j], elig_digits[l]})) return true;
                    }
                }
            }
        } else if constexpr (K == 4) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    for (int l = j + 1; l < n_elig; ++l) {
                        for (int m = l + 1; m < n_elig; ++m) {
                            if (try_dcomb({elig_digits[i], elig_digits[j], elig_digits[l], elig_digits[m]})) {
                                return true;
                            }
                        }
                    }
                }
            }
        }
    }
    return false;
}

}  // namespace

bool find_pointing(const Board& board, Step& out, std::string* detail) {
    for (uint8_t b = 0; b < 9; ++b) {
        const auto& box_cells = BOXES[b];
        for (uint8_t d = 1; d <= 9; ++d) {
            const uint16_t bit = BIT[d];
            std::array<uint8_t, 9> pos{};
            int n_pos = 0;
            for (uint8_t c : box_cells) {
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    pos[n_pos++] = c;
                }
            }
            if (n_pos < 2) continue;

            // Row-confined check
            const uint8_t r0 = ROW[pos[0]];
            bool same_row = true;
            for (int i = 1; i < n_pos; ++i) {
                if (ROW[pos[i]] != r0) {
                    same_row = false;
                    break;
                }
            }
            if (same_row) {
                out.reset(Tech::POINTING_PAIR_TRIPLE, 2);
                for (uint8_t c : ROWS[r0]) {
                    if (BOX[c] != b && board.values[c] == 0 && (board.cands[c] & bit)) {
                        out.eliminations.push_back({c, d});
                    }
                }
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        const char* kind = (n_pos == 2) ? "Pair" : "Triple";
                        *detail = std::string("Pointing ") + kind + " d=" + std::to_string(d) +
                                  " in b" + std::to_string(b + 1) + "->" + unit_name(r0) +
                                  " (" + join_cells(pos.data(), n_pos) + ")";
                    }
                    return true;
                }
            }

            // Col-confined check
            const uint8_t c0 = COL[pos[0]];
            bool same_col = true;
            for (int i = 1; i < n_pos; ++i) {
                if (COL[pos[i]] != c0) {
                    same_col = false;
                    break;
                }
            }
            if (same_col) {
                out.reset(Tech::POINTING_PAIR_TRIPLE, 2);
                for (uint8_t c : COLS[c0]) {
                    if (BOX[c] != b && board.values[c] == 0 && (board.cands[c] & bit)) {
                        out.eliminations.push_back({c, d});
                    }
                }
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        const char* kind = (n_pos == 2) ? "Pair" : "Triple";
                        *detail = std::string("Pointing ") + kind + " d=" + std::to_string(d) +
                                  " in b" + std::to_string(b + 1) + "->" + unit_name(static_cast<uint8_t>(9 + c0)) +
                                  " (" + join_cells(pos.data(), n_pos) + ")";
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_box_line(const Board& board, Step& out, std::string* detail) {
    for (uint8_t u = 0; u < 18; ++u) {
        const auto& unit = UNITS[u];
        for (uint8_t d = 1; d <= 9; ++d) {
            const uint16_t bit = BIT[d];
            std::array<uint8_t, 9> pos{};
            int n_pos = 0;
            for (uint8_t c : unit) {
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    pos[n_pos++] = c;
                }
            }
            if (n_pos < 2) continue;

            const uint8_t b0 = BOX[pos[0]];
            bool same_box = true;
            for (int i = 1; i < n_pos; ++i) {
                if (BOX[pos[i]] != b0) {
                    same_box = false;
                    break;
                }
            }
            if (!same_box) continue;

            out.reset(Tech::BOX_LINE_REDUCTION, 2);
            if (u < 9) {
                for (uint8_t c : BOXES[b0]) {
                    if (ROW[c] != u && board.values[c] == 0 && (board.cands[c] & bit)) {
                        out.eliminations.push_back({c, d});
                    }
                }
            } else {
                const uint8_t col_idx = static_cast<uint8_t>(u - 9);
                for (uint8_t c : BOXES[b0]) {
                    if (COL[c] != col_idx && board.values[c] == 0 && (board.cands[c] & bit)) {
                        out.eliminations.push_back({c, d});
                    }
                }
            }
            if (!out.eliminations.empty()) {
                if (detail != nullptr) {
                    *detail = "Box/Line Reduction d=" + std::to_string(d) + " in " + unit_name(u) +
                              "->b" + std::to_string(b0 + 1) + " (" + join_cells(pos.data(), n_pos) + ")";
                }
                return true;
            }
        }
    }
    return false;
}

bool find_naked_subset(const Board& board, int k, Step& out, std::string* detail) {
    switch (k) {
        case 2: return find_naked_subset_impl<2>(board, Tech::NAKED_PAIR, 2, "Pair", out, detail);
        case 3: return find_naked_subset_impl<3>(board, Tech::NAKED_TRIPLE, 2, "Triple", out, detail);
        case 4: return find_naked_subset_impl<4>(board, Tech::NAKED_QUAD, 3, "Quad", out, detail);
        default: return false;
    }
}

bool find_hidden_subset(const Board& board, int k, Step& out, std::string* detail) {
    switch (k) {
        case 2: return find_hidden_subset_impl<2>(board, Tech::HIDDEN_PAIR, 2, "Pair", out, detail);
        case 3: return find_hidden_subset_impl<3>(board, Tech::HIDDEN_TRIPLE, 2, "Triple", out, detail);
        case 4: return find_hidden_subset_impl<4>(board, Tech::HIDDEN_QUAD, 3, "Quad", out, detail);
        default: return false;
    }
}

bool find_tier2(const Board& board, Step& out, std::string* detail) {
    if (find_pointing(board, out, detail)) return true;
    if (find_box_line(board, out, detail)) return true;
    if (find_naked_subset(board, 2, out, detail)) return true;
    if (find_hidden_subset(board, 2, out, detail)) return true;
    if (find_naked_subset(board, 3, out, detail)) return true;
    return find_hidden_subset(board, 3, out, detail);
}

}  // namespace sudoku

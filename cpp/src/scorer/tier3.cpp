#include "scorer/tier3.hpp"

#include <algorithm>
#include <array>

#include "core/cell_mask.hpp"
#include "core/tables.hpp"
#include "scorer/tier2.hpp"

namespace sudoku {
namespace {

inline constexpr std::array<uint16_t, 3> kStackColMasks = {
    0b000'000'111u,
    0b000'111'000u,
    0b111'000'000u,
};

struct LineMask {
    uint8_t line;
    uint16_t mask;
};

struct ConjPair {
    uint8_t line_or_unit;
    uint8_t c0;
    uint8_t c1;
};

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

std::string join_lines(char prefix, const uint8_t* lines, int n) {
    std::string s;
    for (int i = 0; i < n; ++i) {
        if (i > 0) s += ',';
        s += prefix;
        s += std::to_string(lines[i] + 1);
    }
    return s;
}

std::string join_lines_mask(char prefix, uint16_t mask) {
    std::string s;
    bool first = true;
    for (int i = 0; i < 9; ++i) {
        if ((mask >> i) & 1u) {
            if (!first) s += ',';
            first = false;
            s += prefix;
            s += std::to_string(i + 1);
        }
    }
    return s;
}

// ---------------------------------------------------------------------------
// Basic Fish (X-Wing = 2, Swordfish = 3, Jellyfish = 4)
// ---------------------------------------------------------------------------

template <int Size>
bool find_basic_fish_impl(
    const Board& board,
    Tech tech,
    const char* label,
    Step& out,
    std::string* detail) {
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];

        // Row-based fish (rows -> cols)
        std::array<LineMask, 9> elig_rows{};
        int n_rows = 0;
        for (uint8_t r = 0; r < 9; ++r) {
            uint16_t cm = 0;
            const uint8_t base = static_cast<uint8_t>(r * 9);
            for (uint8_t c = 0; c < 9; ++c) {
                uint8_t cell = static_cast<uint8_t>(base + c);
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    cm |= static_cast<uint16_t>(1u << c);
                }
            }
            int cnt = popcount9(cm);
            if (cnt >= 2 && cnt <= Size) {
                elig_rows[n_rows++] = {r, cm};
            }
        }

        if (n_rows >= Size) {
            auto try_rows = [&](const std::array<LineMask, Size>& comb) -> bool {
                uint16_t cover_mask = 0;
                uint16_t base_row_mask = 0;
                for (int t = 0; t < Size; ++t) {
                    cover_mask |= comb[t].mask;
                    base_row_mask |= static_cast<uint16_t>(1u << comb[t].line);
                }
                if (popcount9(cover_mask) != Size) return false;

                out.reset(tech, 3);
                for (uint8_t r = 0; r < 9; ++r) {
                    if ((base_row_mask >> r) & 1u) continue;
                    unsigned cm = cover_mask;
                    while (cm != 0) {
                        uint8_t c = static_cast<uint8_t>(std::countr_zero(cm));
                        cm &= (cm - 1);
                        uint8_t cell = static_cast<uint8_t>(r * 9 + c);
                        if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                            out.eliminations.push_back({cell, d});
                        }
                    }
                }
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        std::array<uint8_t, Size> rs{};
                        for (int t = 0; t < Size; ++t) rs[t] = comb[t].line;
                        *detail = std::string(label) + " d=" + std::to_string(d) +
                                  " [" + join_lines('r', rs.data(), Size) + "]->[" +
                                  join_lines_mask('c', cover_mask) + "]";
                    }
                    return true;
                }
                return false;
            };

            if constexpr (Size == 2) {
                for (int i = 0; i < n_rows; ++i)
                    for (int j = i + 1; j < n_rows; ++j)
                        if (try_rows({elig_rows[i], elig_rows[j]})) return true;
            } else if constexpr (Size == 3) {
                for (int i = 0; i < n_rows; ++i)
                    for (int j = i + 1; j < n_rows; ++j)
                        for (int k = j + 1; k < n_rows; ++k)
                            if (try_rows({elig_rows[i], elig_rows[j], elig_rows[k]})) return true;
            } else if constexpr (Size == 4) {
                for (int i = 0; i < n_rows; ++i)
                    for (int j = i + 1; j < n_rows; ++j)
                        for (int k = j + 1; k < n_rows; ++k)
                            for (int l = k + 1; l < n_rows; ++l)
                                if (try_rows({elig_rows[i], elig_rows[j], elig_rows[k], elig_rows[l]})) {
                                    return true;
                                }
            }
        }

        // Col-based fish (cols -> rows)
        std::array<LineMask, 9> elig_cols{};
        int n_cols = 0;
        for (uint8_t c = 0; c < 9; ++c) {
            uint16_t rm = 0;
            for (uint8_t r = 0; r < 9; ++r) {
                uint8_t cell = static_cast<uint8_t>(r * 9 + c);
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    rm |= static_cast<uint16_t>(1u << r);
                }
            }
            int cnt = popcount9(rm);
            if (cnt >= 2 && cnt <= Size) {
                elig_cols[n_cols++] = {c, rm};
            }
        }

        if (n_cols >= Size) {
            auto try_cols = [&](const std::array<LineMask, Size>& comb) -> bool {
                uint16_t cover_mask = 0;
                uint16_t base_col_mask = 0;
                for (int t = 0; t < Size; ++t) {
                    cover_mask |= comb[t].mask;
                    base_col_mask |= static_cast<uint16_t>(1u << comb[t].line);
                }
                if (popcount9(cover_mask) != Size) return false;

                out.reset(tech, 3);
                unsigned rm = cover_mask;
                while (rm != 0) {
                    uint8_t r = static_cast<uint8_t>(std::countr_zero(rm));
                    rm &= (rm - 1);
                    for (uint8_t c = 0; c < 9; ++c) {
                        if ((base_col_mask >> c) & 1u) continue;
                        uint8_t cell = static_cast<uint8_t>(r * 9 + c);
                        if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                            out.eliminations.push_back({cell, d});
                        }
                    }
                }
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        std::array<uint8_t, Size> cs{};
                        for (int t = 0; t < Size; ++t) cs[t] = comb[t].line;
                        *detail = std::string(label) + " d=" + std::to_string(d) +
                                  " [" + join_lines('c', cs.data(), Size) + "]->[" +
                                  join_lines_mask('r', cover_mask) + "]";
                    }
                    return true;
                }
                return false;
            };

            if constexpr (Size == 2) {
                for (int i = 0; i < n_cols; ++i)
                    for (int j = i + 1; j < n_cols; ++j)
                        if (try_cols({elig_cols[i], elig_cols[j]})) return true;
            } else if constexpr (Size == 3) {
                for (int i = 0; i < n_cols; ++i)
                    for (int j = i + 1; j < n_cols; ++j)
                        for (int k = j + 1; k < n_cols; ++k)
                            if (try_cols({elig_cols[i], elig_cols[j], elig_cols[k]})) return true;
            } else if constexpr (Size == 4) {
                for (int i = 0; i < n_cols; ++i)
                    for (int j = i + 1; j < n_cols; ++j)
                        for (int k = j + 1; k < n_cols; ++k)
                            for (int l = k + 1; l < n_cols; ++l)
                                if (try_cols({elig_cols[i], elig_cols[j], elig_cols[k], elig_cols[l]})) {
                                    return true;
                                }
            }
        }
    }
    return false;
}

// ---------------------------------------------------------------------------
// Finned / Sashimi Fish (Size = 2 X-Wing, Size = 3 Swordfish; bit 20)
// ---------------------------------------------------------------------------

template <int Size>
bool find_finned_fish_impl(
    const Board& board,
    const char* base_label,
    Step& out,
    std::string* detail) {
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];

        // Row-based finned/sashimi fish (rows -> cols)
        std::array<uint16_t, 9> row_mask{};
        std::array<int, 9> row_cnt{};
        std::array<uint8_t, 9> active_rows{};
        int n_active_r = 0;
        for (uint8_t r = 0; r < 9; ++r) {
            uint16_t cm = 0;
            const uint8_t base_cell = static_cast<uint8_t>(r * 9);
            for (uint8_t c = 0; c < 9; ++c) {
                uint8_t cell = static_cast<uint8_t>(base_cell + c);
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    cm |= static_cast<uint16_t>(1u << c);
                }
            }
            int cnt = popcount9(cm);
            row_mask[r] = cm;
            row_cnt[r] = cnt;
            if (cnt >= 2) active_rows[n_active_r++] = r;
        }

        if (n_active_r >= Size) {
            auto try_rows = [&](const std::array<uint8_t, Size>& rows) -> bool {
                uint16_t row_set_mask = 0;
                for (int t = 0; t < Size; ++t) row_set_mask |= static_cast<uint16_t>(1u << rows[t]);

                for (int fi = 0; fi < Size; ++fi) {
                    const uint8_t r_fin = rows[fi];
                    bool clean_ok = true;
                    uint16_t base_mask = 0;
                    for (int t = 0; t < Size; ++t) {
                        if (t == fi) continue;
                        uint8_t rc = rows[t];
                        if (row_cnt[rc] > Size) {
                            clean_ok = false;
                            break;
                        }
                        base_mask |= row_mask[rc];
                    }
                    if (!clean_ok || popcount9(base_mask) != Size) continue;

                    const uint16_t rf_mask = row_mask[r_fin];
                    const uint16_t fin_mask = static_cast<uint16_t>(rf_mask & ~base_mask);
                    if (fin_mask == 0) continue;
                    const uint16_t overlap = static_cast<uint16_t>(rf_mask & base_mask);
                    if (overlap == 0) continue;

                    int fin_stack = -1;
                    for (int s = 0; s < 3; ++s) {
                        if ((fin_mask & kStackColMasks[s]) == fin_mask) {
                            fin_stack = s;
                            break;
                        }
                    }
                    if (fin_stack == -1) continue;

                    const uint16_t cover_in_stack = static_cast<uint16_t>(base_mask & kStackColMasks[fin_stack]);
                    if (cover_in_stack == 0) continue;

                    const uint8_t fb = static_cast<uint8_t>((r_fin / 3) * 3 + fin_stack);
                    out.reset(Tech::FINNED_X_WING, 3);
                    for (uint8_t cell : BOXES[fb]) {
                        if (((row_set_mask >> ROW[cell]) & 1u) == 0 &&
                            ((cover_in_stack >> COL[cell]) & 1u) != 0 &&
                            board.values[cell] == 0 &&
                            (board.cands[cell] & bit)) {
                            out.eliminations.push_back({cell, d});
                        }
                    }
                    if (!out.eliminations.empty()) {
                        if (detail != nullptr) {
                            const char* kind = ((overlap & kStackColMasks[fin_stack]) != cover_in_stack)
                                                   ? "Sashimi"
                                                   : "Finned";
                            std::string fins;
                            for (int c = 0; c < 9; ++c) {
                                if ((fin_mask >> c) & 1u) {
                                    if (!fins.empty()) fins += ',';
                                    fins += cell_name(static_cast<uint8_t>(r_fin * 9 + c));
                                }
                            }
                            *detail = std::string(kind) + " " + base_label + " d=" + std::to_string(d) +
                                      " [" + join_lines('r', rows.data(), Size) + "]->[" +
                                      join_lines_mask('c', base_mask) + "] fin=[" + fins + "]";
                        }
                        return true;
                    }
                }
                return false;
            };

            if constexpr (Size == 2) {
                for (int i = 0; i < n_active_r; ++i)
                    for (int j = i + 1; j < n_active_r; ++j)
                        if (try_rows({active_rows[i], active_rows[j]})) return true;
            } else if constexpr (Size == 3) {
                for (int i = 0; i < n_active_r; ++i)
                    for (int j = i + 1; j < n_active_r; ++j)
                        for (int k = j + 1; k < n_active_r; ++k)
                            if (try_rows({active_rows[i], active_rows[j], active_rows[k]})) return true;
            }
        }

        // Col-based finned/sashimi fish (cols -> rows)
        std::array<uint16_t, 9> col_mask{};
        std::array<int, 9> col_cnt{};
        std::array<uint8_t, 9> active_cols{};
        int n_active_c = 0;
        for (uint8_t c = 0; c < 9; ++c) {
            uint16_t rm = 0;
            for (uint8_t r = 0; r < 9; ++r) {
                uint8_t cell = static_cast<uint8_t>(r * 9 + c);
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    rm |= static_cast<uint16_t>(1u << r);
                }
            }
            int cnt = popcount9(rm);
            col_mask[c] = rm;
            col_cnt[c] = cnt;
            if (cnt >= 2) active_cols[n_active_c++] = c;
        }

        if (n_active_c >= Size) {
            auto try_cols = [&](const std::array<uint8_t, Size>& cols) -> bool {
                uint16_t col_set_mask = 0;
                for (int t = 0; t < Size; ++t) col_set_mask |= static_cast<uint16_t>(1u << cols[t]);

                for (int fi = 0; fi < Size; ++fi) {
                    const uint8_t c_fin = cols[fi];
                    bool clean_ok = true;
                    uint16_t base_mask = 0;
                    for (int t = 0; t < Size; ++t) {
                        if (t == fi) continue;
                        uint8_t cc = cols[t];
                        if (col_cnt[cc] > Size) {
                            clean_ok = false;
                            break;
                        }
                        base_mask |= col_mask[cc];
                    }
                    if (!clean_ok || popcount9(base_mask) != Size) continue;

                    const uint16_t cf_mask = col_mask[c_fin];
                    const uint16_t fin_mask = static_cast<uint16_t>(cf_mask & ~base_mask);
                    if (fin_mask == 0) continue;
                    const uint16_t overlap = static_cast<uint16_t>(cf_mask & base_mask);
                    if (overlap == 0) continue;

                    int fin_band = -1;
                    for (int b = 0; b < 3; ++b) {
                        if ((fin_mask & kStackColMasks[b]) == fin_mask) {
                            fin_band = b;
                            break;
                        }
                    }
                    if (fin_band == -1) continue;

                    const uint16_t cover_in_band = static_cast<uint16_t>(base_mask & kStackColMasks[fin_band]);
                    if (cover_in_band == 0) continue;

                    const uint8_t fb = static_cast<uint8_t>(fin_band * 3 + (c_fin / 3));
                    out.reset(Tech::FINNED_X_WING, 3);
                    for (uint8_t cell : BOXES[fb]) {
                        if (((col_set_mask >> COL[cell]) & 1u) == 0 &&
                            ((cover_in_band >> ROW[cell]) & 1u) != 0 &&
                            board.values[cell] == 0 &&
                            (board.cands[cell] & bit)) {
                            out.eliminations.push_back({cell, d});
                        }
                    }
                    if (!out.eliminations.empty()) {
                        if (detail != nullptr) {
                            const char* kind = ((overlap & kStackColMasks[fin_band]) != cover_in_band)
                                                   ? "Sashimi"
                                                   : "Finned";
                            std::string fins;
                            for (int r = 0; r < 9; ++r) {
                                if ((fin_mask >> r) & 1u) {
                                    if (!fins.empty()) fins += ',';
                                    fins += cell_name(static_cast<uint8_t>(r * 9 + c_fin));
                                }
                            }
                            *detail = std::string(kind) + " " + base_label + " d=" + std::to_string(d) +
                                      " [" + join_lines('c', cols.data(), Size) + "]->[" +
                                      join_lines_mask('r', base_mask) + "] fin=[" + fins + "]";
                        }
                        return true;
                    }
                }
                return false;
            };

            if constexpr (Size == 2) {
                for (int i = 0; i < n_active_c; ++i)
                    for (int j = i + 1; j < n_active_c; ++j)
                        if (try_cols({active_cols[i], active_cols[j]})) return true;
            } else if constexpr (Size == 3) {
                for (int i = 0; i < n_active_c; ++i)
                    for (int j = i + 1; j < n_active_c; ++j)
                        for (int k = j + 1; k < n_active_c; ++k)
                            if (try_cols({active_cols[i], active_cols[j], active_cols[k]})) return true;
            }
        }
    }
    return false;
}

// ---------------------------------------------------------------------------
// Unique Rectangles (Types 1-6, Hidden UR) & 6-Cell Unique Loop (bit 9)
// ---------------------------------------------------------------------------

struct UrPairCand {
    uint8_t a = 0;
    uint8_t b = 0;
    uint16_t mask = 0;
};

std::array<uint16_t, kUnits> compute_unit_placed_masks(const Board& board) noexcept {
    std::array<uint16_t, kUnits> placed{};
    for (int u = 0; u < kUnits; ++u) {
        uint16_t m = 0;
        for (uint8_t c : UNITS[u]) {
            const uint8_t v = board.values[c];
            if (v != 0) m |= BIT[v];
        }
        placed[u] = m;
    }
    return placed;
}

int rect_pair_candidates(
    const std::array<uint8_t, 4>& rect,
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    std::array<UrPairCand, 4>& out) noexcept {
    std::array<uint16_t, 4> seen_masks{};
    int n_seen = 0;
    for (uint8_t q : rect) {
        const uint16_t m = board.cands[q];
        if (popcount9(m) == 2) {
            bool dup = false;
            for (int i = 0; i < n_seen; ++i) {
                if (seen_masks[i] == m) {
                    dup = true;
                    break;
                }
            }
            if (!dup) seen_masks[n_seen++] = m;
        }
    }
    if (n_seen == 0) return 0;

    const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
    const uint16_t rect_placed = static_cast<uint16_t>(
        placed[ROW[q0]] | placed[ROW[q2]] |
        placed[9 + COL[q0]] | placed[9 + COL[q1]] |
        placed[18 + BOX[q0]] | placed[18 + BOX[q3]]);

    int n_out = 0;
    for (int i = 0; i < n_seen; ++i) {
        const uint16_t pm = seen_masks[i];
        if ((rect_placed & pm) != 0) continue;
        const uint8_t a = lsb_digit(pm);
        const uint8_t b = lsb_digit(static_cast<uint16_t>(pm ^ BIT[a]));
        out[n_out++] = UrPairCand{a, b, pm};
    }
    if (n_out > 1) {
        std::sort(out.begin(), out.begin() + n_out, [](const UrPairCand& x, const UrPairCand& y) {
            return x.a != y.a ? x.a < y.a : x.b < y.b;
        });
    }
    return n_out;
}

bool find_ur_type1(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            uint8_t roof = 0;
            int n_roof = 0;
            for (uint8_t q : rect) {
                if (board.cands[q] != pair_mask) {
                    roof = q;
                    ++n_roof;
                }
            }
            if (n_roof == 1) {
                const uint16_t hit = static_cast<uint16_t>(board.cands[roof] & pair_mask);
                if (hit != 0) {
                    out.reset(Tech::UNIQUE_RECTANGLE, 3);
                    for_each_digit(hit, [&](uint8_t d) {
                        out.eliminations.push_back({roof, d});
                    });
                    if (detail != nullptr) {
                        *detail = "UR Type 1 {" + std::to_string(a) + "," + std::to_string(b) +
                                  "} (" + join_cells(rect.data(), 4) + ") roof " + cell_name(roof);
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_ur_type2(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            std::array<uint8_t, 4> roofs{};
            int n_roof = 0;
            for (uint8_t q : rect) {
                if (board.cands[q] != pair_mask) roofs[n_roof++] = q;
            }
            if (n_roof != 2) continue;
            const uint8_t r_a = roofs[0];
            const uint8_t r_b = roofs[1];
            if (!PEER_MASK[r_a].test(r_b)) continue;
            if ((board.cands[r_a] & pair_mask) == 0 || (board.cands[r_b] & pair_mask) == 0) continue;

            const uint16_t extra_a = static_cast<uint16_t>(board.cands[r_a] & (kAllCands ^ pair_mask));
            const uint16_t extra_b = static_cast<uint16_t>(board.cands[r_b] & (kAllCands ^ pair_mask));
            if (extra_a == extra_b && popcount9(extra_a) == 1) {
                const uint8_t x = lsb_digit(extra_a);
                const CellMask targets = PEER_MASK[r_a] & PEER_MASK[r_b];
                out.reset(Tech::UNIQUE_RECTANGLE, 3);
                targets.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & extra_a)) {
                        out.eliminations.push_back({t, x});
                    }
                });
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        *detail = "UR Type 2 {" + std::to_string(a) + "," + std::to_string(b) +
                                  "}+{" + std::to_string(x) + "} (" + join_cells(rect.data(), 4) +
                                  ") roofs " + cell_name(r_a) + "," + cell_name(r_b);
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool try_ur_type3_in_unit(
    const Board& board,
    uint8_t u,
    uint8_t r_a,
    uint8_t r_b,
    uint16_t pair_mask,
    uint16_t union_extra,
    int n_extra,
    Step& out,
    std::array<uint8_t, 3>& out_partners,
    int& out_m,
    uint16_t& out_subset_mask) {
    const auto& unit = UNITS[u];
    for (int m = 1; m <= 3; ++m) {
        const int k = m + 1;
        if (n_extra > k) continue;

        std::array<uint8_t, 9> eligible{};
        int n_elig = 0;
        for (uint8_t p : unit) {
            if (board.values[p] == 0 &&
                p != r_a && p != r_b &&
                (board.cands[p] & pair_mask) == 0 &&
                popcount9(static_cast<uint16_t>(union_extra | board.cands[p])) <= k) {
                eligible[n_elig++] = p;
            }
        }
        if (n_elig < m) continue;

        auto test_partners = [&](const std::array<uint8_t, 3>& ps, int pm) -> bool {
            uint16_t subset_mask = union_extra;
            for (int t = 0; t < pm; ++t) subset_mask |= board.cands[ps[t]];
            if (popcount9(subset_mask) != k) return false;

            out.reset(Tech::UNIQUE_RECTANGLE, 3);
            for (uint8_t tc : unit) {
                if (board.values[tc] != 0 || tc == r_a || tc == r_b) continue;
                bool is_partner = false;
                for (int t = 0; t < pm; ++t) {
                    if (ps[t] == tc) {
                        is_partner = true;
                        break;
                    }
                }
                if (is_partner) continue;
                uint16_t hit = static_cast<uint16_t>(board.cands[tc] & subset_mask);
                if (hit != 0) {
                    for_each_digit(hit, [&](uint8_t d) {
                        out.eliminations.push_back({tc, d});
                    });
                }
            }
            if (!out.eliminations.empty()) {
                out_partners = ps;
                out_m = pm;
                out_subset_mask = subset_mask;
                return true;
            }
            return false;
        };

        if (m == 1) {
            for (int i = 0; i < n_elig; ++i) {
                if (test_partners({eligible[i], 0, 0}, 1)) return true;
            }
        } else if (m == 2) {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    if (test_partners({eligible[i], eligible[j], 0}, 2)) return true;
                }
            }
        } else {
            for (int i = 0; i < n_elig; ++i) {
                for (int j = i + 1; j < n_elig; ++j) {
                    for (int l = j + 1; l < n_elig; ++l) {
                        if (test_partners({eligible[i], eligible[j], eligible[l]}, 3)) return true;
                    }
                }
            }
        }
    }
    return false;
}

bool find_ur_type3(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            std::array<uint8_t, 4> roofs{};
            int n_roof = 0;
            for (uint8_t q : rect) {
                if (board.cands[q] != pair_mask) roofs[n_roof++] = q;
            }
            if (n_roof != 2) continue;
            const uint8_t r_a = roofs[0];
            const uint8_t r_b = roofs[1];
            if (!PEER_MASK[r_a].test(r_b)) continue;
            if ((board.cands[r_a] & pair_mask) == 0 || (board.cands[r_b] & pair_mask) == 0) continue;

            const uint16_t union_extra = static_cast<uint16_t>(
                (board.cands[r_a] | board.cands[r_b]) & (kAllCands ^ pair_mask));
            const int n_extra = popcount9(union_extra);
            if (n_extra == 0 || n_extra > 4) continue;

            for (uint8_t u : CELL_UNITS[r_a]) {
                if (u != CELL_UNITS[r_b][0] && u != CELL_UNITS[r_b][1] && u != CELL_UNITS[r_b][2]) {
                    continue;
                }
                std::array<uint8_t, 3> partners{};
                int pm = 0;
                uint16_t subset_mask = 0;
                if (try_ur_type3_in_unit(
                        board, u, r_a, r_b, pair_mask, union_extra, n_extra,
                        out, partners, pm, subset_mask)) {
                    if (detail != nullptr) {
                        *detail = "UR Type 3 {" + std::to_string(a) + "," + std::to_string(b) +
                                  "} subset={" + join_digits_mask(subset_mask) + "} in " +
                                  unit_name(u) + " (" + join_cells(rect.data(), 4) + ") roofs " +
                                  cell_name(r_a) + "," + cell_name(r_b) + " partners=[" +
                                  join_cells(partners.data(), pm) + "]";
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_ur_type4(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            std::array<uint8_t, 4> roofs{};
            int n_roof = 0;
            for (uint8_t q : rect) {
                if (board.cands[q] != pair_mask) roofs[n_roof++] = q;
            }
            if (n_roof != 2) continue;
            const uint8_t r_a = roofs[0];
            const uint8_t r_b = roofs[1];
            if (!PEER_MASK[r_a].test(r_b)) continue;
            if ((board.cands[r_a] & pair_mask) == 0 || (board.cands[r_b] & pair_mask) == 0) continue;

            for (uint8_t u : CELL_UNITS[r_a]) {
                if (u != CELL_UNITS[r_b][0] && u != CELL_UNITS[r_b][1] && u != CELL_UNITS[r_b][2]) {
                    continue;
                }
                const auto& unit = UNITS[u];
                const std::array<std::pair<uint8_t, uint8_t>, 2> order = {{{a, b}, {b, a}}};
                for (const auto [strong_d, elim_d] : order) {
                    const uint16_t s_bit = BIT[strong_d];
                    if ((board.cands[r_a] & s_bit) == 0 || (board.cands[r_b] & s_bit) == 0) continue;
                    const uint16_t e_bit = BIT[elim_d];
                    const bool has_a = (board.cands[r_a] & e_bit) != 0;
                    const bool has_b = (board.cands[r_b] & e_bit) != 0;
                    if (!has_a && !has_b) continue;

                    bool confined = true;
                    for (uint8_t c : unit) {
                        if (c != r_a && c != r_b && board.values[c] == 0 && (board.cands[c] & s_bit)) {
                            confined = false;
                            break;
                        }
                    }
                    if (confined) {
                        out.reset(Tech::UNIQUE_RECTANGLE, 3);
                        if (has_a) out.eliminations.push_back({r_a, elim_d});
                        if (has_b) out.eliminations.push_back({r_b, elim_d});
                        if (detail != nullptr) {
                            *detail = "UR Type 4 {" + std::to_string(a) + "," + std::to_string(b) +
                                      "} strong " + std::to_string(strong_d) + " in " + unit_name(u) +
                                      " (" + join_cells(rect.data(), 4) + ") roofs " +
                                      cell_name(r_a) + "," + cell_name(r_b) + " -> elim " +
                                      std::to_string(elim_d);
                        }
                        return true;
                    }
                }
            }
        }
    }
    return false;
}

bool find_ur_type5(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        const CellMask rect_mask = CELL_BIT[q0] | CELL_BIT[q1] | CELL_BIT[q2] | CELL_BIT[q3];
        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            std::array<uint8_t, 4> roofs{};
            int n_roof = 0;
            for (uint8_t q : rect) {
                if (board.cands[q] != pair_mask) roofs[n_roof++] = q;
            }
            if (n_roof != 2 && n_roof != 3) continue;
            if (n_roof == 2 && PEER_MASK[roofs[0]].test(roofs[1])) continue;
            bool all_have_pair = true;
            for (int r = 0; r < n_roof; ++r) {
                if ((board.cands[roofs[r]] & pair_mask) == 0) {
                    all_have_pair = false;
                    break;
                }
            }
            if (!all_have_pair) continue;

            const uint16_t extra0 = static_cast<uint16_t>(board.cands[roofs[0]] & (kAllCands ^ pair_mask));
            if (popcount9(extra0) != 1) continue;
            bool all_same = true;
            for (int r = 1; r < n_roof; ++r) {
                if ((board.cands[roofs[r]] & (kAllCands ^ pair_mask)) != extra0) {
                    all_same = false;
                    break;
                }
            }
            if (!all_same) continue;

            const uint8_t x = lsb_digit(extra0);
            CellMask target_mask = ALL_CELLS_MASK;
            for (int r = 0; r < n_roof; ++r) target_mask &= PEER_MASK[roofs[r]];
            target_mask &= ~rect_mask;
            if (target_mask.none()) continue;

            out.reset(Tech::UNIQUE_RECTANGLE, 3);
            target_mask.for_each([&](uint8_t t) {
                if (board.values[t] == 0 && (board.cands[t] & extra0)) {
                    out.eliminations.push_back({t, x});
                }
            });
            if (!out.eliminations.empty()) {
                if (detail != nullptr) {
                    *detail = "UR Type 5 {" + std::to_string(a) + "," + std::to_string(b) +
                              "}+{" + std::to_string(x) + "} (" + join_cells(rect.data(), 4) +
                              ") roofs " + join_cells(roofs.data(), n_roof);
                }
                return true;
            }
        }
    }
    return false;
}

bool find_ur_type6(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        const uint8_t r1 = ROW[q0], r2 = ROW[q2];
        const uint8_t c1 = COL[q0], c2 = COL[q1];
        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            const bool f0 = (board.cands[q0] == pair_mask);
            const bool f1 = (board.cands[q1] == pair_mask);
            const bool f2 = (board.cands[q2] == pair_mask);
            const bool f3 = (board.cands[q3] == pair_mask);
            uint8_t roof0 = 0, roof1 = 0;
            if (f0 && f3 && !f1 && !f2) {
                roof0 = q1;
                roof1 = q2;
            } else if (f1 && f2 && !f0 && !f3) {
                roof0 = q0;
                roof1 = q3;
            } else {
                continue;
            }
            if ((board.cands[roof0] & pair_mask) == 0 || (board.cands[roof1] & pair_mask) == 0) continue;

            // Locked inner order: d_strong in (a, b) -> parallel rows (r1, r2) -> parallel cols (c1, c2)
            const std::array<uint8_t, 2> ds = {a, b};
            for (uint8_t d_strong : ds) {
                const uint16_t s_bit = BIT[d_strong];
                if ((board.cands[roof0] & s_bit) == 0 || (board.cands[roof1] & s_bit) == 0) continue;

                bool rows_ok = true;
                for (uint8_t c : ROWS[r1]) {
                    if (c != q0 && c != q1 && board.values[c] == 0 && (board.cands[c] & s_bit)) {
                        rows_ok = false;
                        break;
                    }
                }
                if (rows_ok) {
                    for (uint8_t c : ROWS[r2]) {
                        if (c != q2 && c != q3 && board.values[c] == 0 && (board.cands[c] & s_bit)) {
                            rows_ok = false;
                            break;
                        }
                    }
                }
                if (rows_ok) {
                    out.reset(Tech::UNIQUE_RECTANGLE, 3);
                    out.eliminations.push_back({roof0, d_strong});
                    out.eliminations.push_back({roof1, d_strong});
                    if (detail != nullptr) {
                        *detail = "UR Type 6 {" + std::to_string(a) + "," + std::to_string(b) +
                                  "} strong " + std::to_string(d_strong) + " in r" +
                                  std::to_string(r1 + 1) + ",r" + std::to_string(r2 + 1) +
                                  " (" + join_cells(rect.data(), 4) + ") roofs " +
                                  cell_name(roof0) + "," + cell_name(roof1) + " -> elim " +
                                  std::to_string(d_strong);
                    }
                    return true;
                }

                bool cols_ok = true;
                for (uint8_t c : COLS[c1]) {
                    if (c != q0 && c != q2 && board.values[c] == 0 && (board.cands[c] & s_bit)) {
                        cols_ok = false;
                        break;
                    }
                }
                if (cols_ok) {
                    for (uint8_t c : COLS[c2]) {
                        if (c != q1 && c != q3 && board.values[c] == 0 && (board.cands[c] & s_bit)) {
                            cols_ok = false;
                            break;
                        }
                    }
                }
                if (cols_ok) {
                    out.reset(Tech::UNIQUE_RECTANGLE, 3);
                    out.eliminations.push_back({roof0, d_strong});
                    out.eliminations.push_back({roof1, d_strong});
                    if (detail != nullptr) {
                        *detail = "UR Type 6 {" + std::to_string(a) + "," + std::to_string(b) +
                                  "} strong " + std::to_string(d_strong) + " in c" +
                                  std::to_string(c1 + 1) + ",c" + std::to_string(c2 + 1) +
                                  " (" + join_cells(rect.data(), 4) + ") roofs " +
                                  cell_name(roof0) + "," + cell_name(roof1) + " -> elim " +
                                  std::to_string(d_strong);
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_hidden_ur(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (const auto& rect : UR_RECTS) {
        const uint8_t q0 = rect[0], q1 = rect[1], q2 = rect[2], q3 = rect[3];
        if (board.values[q0] || board.values[q1] || board.values[q2] || board.values[q3]) continue;

        std::array<UrPairCand, 4> pairs{};
        const int np = rect_pair_candidates(rect, board, placed, pairs);
        for (int pi = 0; pi < np; ++pi) {
            const uint8_t a = pairs[pi].a;
            const uint8_t b = pairs[pi].b;
            const uint16_t pair_mask = pairs[pi].mask;
            for (int f_idx = 0; f_idx < 4; ++f_idx) {
                if (board.cands[rect[f_idx]] != pair_mask) continue;
                const int opp_idx = 3 - f_idx;
                const uint8_t opp = rect[opp_idx];
                const uint8_t adj_r = rect[opp_idx ^ 1];
                const uint8_t adj_c = rect[opp_idx ^ 2];
                const auto& row_u = ROWS[ROW[opp]];
                const auto& col_u = COLS[COL[opp]];

                const std::array<std::pair<uint8_t, uint8_t>, 2> order = {{{a, b}, {b, a}}};
                for (const auto [keep_d, elim_d] : order) {
                    if ((board.cands[opp] & BIT[elim_d]) == 0) continue;
                    const uint16_t k_bit = BIT[keep_d];
                    if ((board.cands[adj_r] & k_bit) == 0 || (board.cands[adj_c] & k_bit) == 0) continue;

                    bool row_ok = true;
                    for (uint8_t c : row_u) {
                        if (c != opp && c != adj_r && board.values[c] == 0 && (board.cands[c] & k_bit)) {
                            row_ok = false;
                            break;
                        }
                    }
                    if (!row_ok) continue;
                    bool col_ok = true;
                    for (uint8_t c : col_u) {
                        if (c != opp && c != adj_c && board.values[c] == 0 && (board.cands[c] & k_bit)) {
                            col_ok = false;
                            break;
                        }
                    }
                    if (col_ok) {
                        out.reset(Tech::UNIQUE_RECTANGLE, 3);
                        out.eliminations.push_back({opp, elim_d});
                        if (detail != nullptr) {
                            *detail = "Hidden UR {" + std::to_string(a) + "," + std::to_string(b) +
                                      "} floor " + cell_name(rect[f_idx]) + " strong " +
                                      std::to_string(keep_d) + " at " + cell_name(opp) + " (" +
                                      join_cells(rect.data(), 4) + ") -> elim " + std::to_string(elim_d);
                        }
                        return true;
                    }
                }
            }
        }
    }
    return false;
}

bool find_unique_loop_6(
    const Board& board,
    const std::array<uint16_t, kUnits>& placed,
    Step& out,
    std::string* detail) {
    for (uint8_t a = 1; a <= 8; ++a) {
        const uint16_t bit_a = BIT[a];
        for (uint8_t b = static_cast<uint8_t>(a + 1); b <= 9; ++b) {
            const uint16_t pair_mask = static_cast<uint16_t>(bit_a | BIT[b]);

            int n_floors_raw = 0;
            for (uint8_t c = 0; c < kCells; ++c) {
                if (board.values[c] == 0 && board.cands[c] == pair_mask) {
                    ++n_floors_raw;
                }
            }
            if (n_floors_raw < 4) continue;

            std::array<uint8_t, kCells> pool{};
            int n_pool = 0;
            CellMask pool_mask = CellMask::empty();
            std::array<uint8_t, kCells> is_roof{};
            int n_floors = 0;

            for (uint8_t c = 0; c < kCells; ++c) {
                if (board.values[c] == 0 && (board.cands[c] & pair_mask) != 0) {
                    const uint16_t cell_placed = static_cast<uint16_t>(
                        placed[CELL_UNITS[c][0]] |
                        placed[CELL_UNITS[c][1]] |
                        placed[CELL_UNITS[c][2]]);
                    if ((cell_placed & pair_mask) != 0) continue;
                    pool[n_pool++] = c;
                    pool_mask.set(c);
                    if (board.cands[c] != pair_mask) {
                        is_roof[c] = 1;
                    } else {
                        ++n_floors;
                    }
                }
            }
            if (n_pool < 6 || n_floors < 4) continue;

            // Strictly ascending adjacency lists per pool cell
            std::array<std::array<uint8_t, 20>, kCells> adj{};
            std::array<uint8_t, kCells> adj_len{};
            for (int i = 0; i < n_pool; ++i) {
                uint8_t c = pool[i];
                uint8_t len = 0;
                const CellMask nbrs = PEER_MASK[c] & pool_mask;
                nbrs.for_each([&](uint8_t p) { adj[c][len++] = p; });
                adj_len[c] = len;
            }

            // Canonical 6-cycle DFS: v0 minimum, v1 < v5, roof_cnt in {1, 2},
            // explicit distinct-node guards + exact 27-bit deadly-pattern unit invariant
            // (count_even[u] == count_odd[u] <= 1 for all u in 0..26).
            for (int i0 = 0; i0 < n_pool; ++i0) {
                const uint8_t v0 = pool[i0];
                const int r0 = is_roof[v0];
                const uint32_t even0 = CELL_UNIT_MASK[v0];

                for (uint8_t i1 = 0; i1 < adj_len[v0]; ++i1) {
                    const uint8_t v1 = adj[v0][i1];
                    if (v1 <= v0) continue;
                    const int r1 = r0 + is_roof[v1];
                    if (r1 > 2) continue;
                    const uint32_t odd1 = CELL_UNIT_MASK[v1];

                    for (uint8_t i2 = 0; i2 < adj_len[v1]; ++i2) {
                        const uint8_t v2 = adj[v1][i2];
                        if (v2 <= v0 || v2 == v1) continue;
                        if ((even0 & CELL_UNIT_MASK[v2]) != 0) continue;
                        const int r2 = r1 + is_roof[v2];
                        if (r2 > 2) continue;
                        const uint32_t even2 = even0 | CELL_UNIT_MASK[v2];

                        for (uint8_t i3 = 0; i3 < adj_len[v2]; ++i3) {
                            const uint8_t v3 = adj[v2][i3];
                            if (v3 <= v0 || v3 == v1 || v3 == v2) continue;
                            if ((odd1 & CELL_UNIT_MASK[v3]) != 0) continue;
                            const int r3 = r2 + is_roof[v3];
                            if (r3 > 2) continue;
                            const uint32_t odd3 = odd1 | CELL_UNIT_MASK[v3];

                            for (uint8_t i4 = 0; i4 < adj_len[v3]; ++i4) {
                                const uint8_t v4 = adj[v3][i4];
                                if (v4 <= v0 || v4 == v1 || v4 == v2 || v4 == v3) continue;
                                if ((even2 & CELL_UNIT_MASK[v4]) != 0) continue;
                                const int r4 = r3 + is_roof[v4];
                                if (r4 > 2) continue;
                                const uint32_t even4 = even2 | CELL_UNIT_MASK[v4];

                                for (uint8_t i5 = 0; i5 < adj_len[v4]; ++i5) {
                                    const uint8_t v5 = adj[v4][i5];
                                    if (v5 <= v1 || v5 == v2 || v5 == v3 || v5 == v4 ||
                                        !PEER_MASK[v5].test(v0)) {
                                        continue;
                                    }
                                    if ((odd3 & CELL_UNIT_MASK[v5]) != 0) continue;
                                    const int r5 = r4 + is_roof[v5];
                                    if (r5 == 0 || r5 > 2) continue;
                                    const uint32_t odd5 = odd3 | CELL_UNIT_MASK[v5];

                                    if (even4 != odd5) continue;

                                    const std::array<uint8_t, 6> path = {v0, v1, v2, v3, v4, v5};
                                    std::array<uint8_t, 2> roofs{};
                                    int n_roof = 0;
                                    for (uint8_t c : path) {
                                        if (is_roof[c]) roofs[n_roof++] = c;
                                    }
                                    if (n_roof == 2 && roofs[0] > roofs[1]) {
                                        std::swap(roofs[0], roofs[1]);
                                    }

                                    // 1. UL-6 Type 1 (1 roof)
                                    if (n_roof == 1) {
                                        const uint8_t r = roofs[0];
                                        const uint16_t hit = static_cast<uint16_t>(board.cands[r] & pair_mask);
                                        if (hit != 0) {
                                            out.reset(Tech::UNIQUE_RECTANGLE, 3);
                                            for_each_digit(hit, [&](uint8_t d) {
                                                out.eliminations.push_back({r, d});
                                            });
                                            if (detail != nullptr) {
                                                *detail = "Unique Loop (6) Type 1 {" + std::to_string(a) +
                                                          "," + std::to_string(b) + "} (" +
                                                          join_cells(path.data(), 6) + ") roof " + cell_name(r);
                                            }
                                            return true;
                                        }
                                        continue;
                                    }

                                    // n_roof == 2 (r_a < r_b)
                                    const uint8_t r_a = roofs[0];
                                    const uint8_t r_b = roofs[1];
                                    const uint16_t extra_a = static_cast<uint16_t>(
                                        board.cands[r_a] & (kAllCands ^ pair_mask));
                                    const uint16_t extra_b = static_cast<uint16_t>(
                                        board.cands[r_b] & (kAllCands ^ pair_mask));

                                    // 2. UL-6 Type 2 (peering or non-peering roofs, same single extra digit x)
                                    if (extra_a == extra_b && popcount9(extra_a) == 1) {
                                        const uint8_t x = lsb_digit(extra_a);
                                        const CellMask target_mask = PEER_MASK[r_a] & PEER_MASK[r_b];
                                        if (target_mask.any()) {
                                            out.reset(Tech::UNIQUE_RECTANGLE, 3);
                                            target_mask.for_each([&](uint8_t t) {
                                                if (board.values[t] == 0 && (board.cands[t] & extra_a)) {
                                                    out.eliminations.push_back({t, x});
                                                }
                                            });
                                            if (!out.eliminations.empty()) {
                                                if (detail != nullptr) {
                                                    *detail = "Unique Loop (6) Type 2 {" + std::to_string(a) +
                                                              "," + std::to_string(b) + "}+{" +
                                                              std::to_string(x) + "} (" +
                                                              join_cells(path.data(), 6) + ") roofs " +
                                                              cell_name(r_a) + "," + cell_name(r_b);
                                                }
                                                return true;
                                            }
                                        }
                                    }

                                    // Types 3 & 4 require peering roofs (opposite parity guaranteed)
                                    if (!PEER_MASK[r_a].test(r_b)) continue;

                                    std::array<uint8_t, 3> shared_units{};
                                    int n_shared = 0;
                                    for (uint8_t u : CELL_UNITS[r_a]) {
                                        if (u == CELL_UNITS[r_b][0] || u == CELL_UNITS[r_b][1] ||
                                            u == CELL_UNITS[r_b][2]) {
                                            shared_units[n_shared++] = u;
                                        }
                                    }

                                    // 3. UL-6 Type 3
                                    const uint16_t union_extra = static_cast<uint16_t>(extra_a | extra_b);
                                    const int n_extra = popcount9(union_extra);
                                    if (n_extra >= 1 && n_extra <= 4) {
                                        for (int si = 0; si < n_shared; ++si) {
                                            const uint8_t u = shared_units[si];
                                            std::array<uint8_t, 3> partners{};
                                            int pm = 0;
                                            uint16_t subset_mask = 0;
                                            if (try_ur_type3_in_unit(
                                                    board, u, r_a, r_b, pair_mask, union_extra, n_extra,
                                                    out, partners, pm, subset_mask)) {
                                                if (detail != nullptr) {
                                                    *detail = "Unique Loop (6) Type 3 {" + std::to_string(a) +
                                                              "," + std::to_string(b) + "} subset={" +
                                                              join_digits_mask(subset_mask) + "} in " +
                                                              unit_name(u) + " (" + join_cells(path.data(), 6) +
                                                              ") roofs " + cell_name(r_a) + "," +
                                                              cell_name(r_b) + " partners=[" +
                                                              join_cells(partners.data(), pm) + "]";
                                                }
                                                return true;
                                            }
                                        }
                                    }

                                    // 4. UL-6 Type 4
                                    for (int si = 0; si < n_shared; ++si) {
                                        const uint8_t u = shared_units[si];
                                        const auto& unit = UNITS[u];
                                        const std::array<std::pair<uint8_t, uint8_t>, 2> order = {{{a, b}, {b, a}}};
                                        for (const auto [strong_d, elim_d] : order) {
                                            const uint16_t s_bit = BIT[strong_d];
                                            if ((board.cands[r_a] & s_bit) == 0 ||
                                                (board.cands[r_b] & s_bit) == 0) {
                                                continue;
                                            }
                                            const uint16_t e_bit = BIT[elim_d];
                                            const bool has_a = (board.cands[r_a] & e_bit) != 0;
                                            const bool has_b = (board.cands[r_b] & e_bit) != 0;
                                            if (!has_a && !has_b) continue;

                                            bool confined = true;
                                            for (uint8_t c : unit) {
                                                if (c != r_a && c != r_b && board.values[c] == 0 &&
                                                    (board.cands[c] & s_bit)) {
                                                    confined = false;
                                                    break;
                                                }
                                            }
                                            if (confined) {
                                                out.reset(Tech::UNIQUE_RECTANGLE, 3);
                                                if (has_a) out.eliminations.push_back({r_a, elim_d});
                                                if (has_b) out.eliminations.push_back({r_b, elim_d});
                                                if (detail != nullptr) {
                                                    *detail = "Unique Loop (6) Type 4 {" + std::to_string(a) +
                                                              "," + std::to_string(b) + "} strong " +
                                                              std::to_string(strong_d) + " in " + unit_name(u) +
                                                              " (" + join_cells(path.data(), 6) + ") roofs " +
                                                              cell_name(r_a) + "," + cell_name(r_b) +
                                                              " -> elim " + std::to_string(elim_d);
                                                }
                                                return true;
                                            }
                                        }
                                    }
                                }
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

bool find_x_wing(const Board& board, Step& out, std::string* detail) {
    return find_basic_fish_impl<2>(board, Tech::X_WING, "X-Wing", out, detail);
}

bool find_swordfish(const Board& board, Step& out, std::string* detail) {
    return find_basic_fish_impl<3>(board, Tech::SWORDFISH, "Swordfish", out, detail);
}

bool find_jellyfish(const Board& board, Step& out, std::string* detail) {
    return find_basic_fish_impl<4>(board, Tech::JELLYFISH, "Jellyfish", out, detail);
}

bool find_finned_x_wing(const Board& board, Step& out, std::string* detail) {
    return find_finned_fish_impl<2>(board, "X-Wing", out, detail);
}

bool find_finned_swordfish(const Board& board, Step& out, std::string* detail) {
    return find_finned_fish_impl<3>(board, "Swordfish", out, detail);
}

bool find_skyscraper(const Board& board, Step& out, std::string* detail) {
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];

        // Row-based skyscrapers (shared column base)
        std::array<ConjPair, 9> conj_rows{};
        int n_rows = 0;
        for (uint8_t r = 0; r < 9; ++r) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t c : ROWS[r]) {
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    if (cnt < 2) pos[cnt] = c;
                    ++cnt;
                }
            }
            if (cnt == 2) conj_rows[n_rows++] = {r, pos[0], pos[1]};
        }

        for (int i = 0; i < n_rows; ++i) {
            for (int j = i + 1; j < n_rows; ++j) {
                const auto [r1, a1, a2] = conj_rows[i];
                const auto [r2, b1, b2] = conj_rows[j];
                const uint16_t m1 = static_cast<uint16_t>((1u << COL[a1]) | (1u << COL[a2]));
                const uint16_t m2 = static_cast<uint16_t>((1u << COL[b1]) | (1u << COL[b2]));
                const uint16_t shared = static_cast<uint16_t>(m1 & m2);
                if (popcount9(shared) != 1) continue;

                const uint8_t base_col = static_cast<uint8_t>(std::countr_zero(static_cast<unsigned>(shared)));
                const uint8_t roof1 = (COL[a1] == base_col) ? a2 : a1;
                const uint8_t roof2 = (COL[b1] == base_col) ? b2 : b1;
                const CellMask targets = PEER_MASK[roof1] & PEER_MASK[roof2];
                out.reset(Tech::SKYSCRAPER, 3);
                targets.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & bit)) {
                        out.eliminations.push_back({t, d});
                    }
                });
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        *detail = "Skyscraper d=" + std::to_string(d) + " r" + std::to_string(r1 + 1) +
                                  "/r" + std::to_string(r2 + 1) + " (base c" +
                                  std::to_string(base_col + 1) + ", roofs " + cell_name(roof1) +
                                  "," + cell_name(roof2) + ")";
                    }
                    return true;
                }
            }
        }

        // Col-based skyscrapers (shared row base)
        std::array<ConjPair, 9> conj_cols{};
        int n_cols = 0;
        for (uint8_t c = 0; c < 9; ++c) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t cell : COLS[c]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    if (cnt < 2) pos[cnt] = cell;
                    ++cnt;
                }
            }
            if (cnt == 2) conj_cols[n_cols++] = {c, pos[0], pos[1]};
        }

        for (int i = 0; i < n_cols; ++i) {
            for (int j = i + 1; j < n_cols; ++j) {
                const auto [c1, a1, a2] = conj_cols[i];
                const auto [c2, b1, b2] = conj_cols[j];
                const uint16_t m1 = static_cast<uint16_t>((1u << ROW[a1]) | (1u << ROW[a2]));
                const uint16_t m2 = static_cast<uint16_t>((1u << ROW[b1]) | (1u << ROW[b2]));
                const uint16_t shared = static_cast<uint16_t>(m1 & m2);
                if (popcount9(shared) != 1) continue;

                const uint8_t base_row = static_cast<uint8_t>(std::countr_zero(static_cast<unsigned>(shared)));
                const uint8_t roof1 = (ROW[a1] == base_row) ? a2 : a1;
                const uint8_t roof2 = (ROW[b1] == base_row) ? b2 : b1;
                const CellMask targets = PEER_MASK[roof1] & PEER_MASK[roof2];
                out.reset(Tech::SKYSCRAPER, 3);
                targets.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & bit)) {
                        out.eliminations.push_back({t, d});
                    }
                });
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        *detail = "Skyscraper d=" + std::to_string(d) + " c" + std::to_string(c1 + 1) +
                                  "/c" + std::to_string(c2 + 1) + " (base r" +
                                  std::to_string(base_row + 1) + ", roofs " + cell_name(roof1) +
                                  "," + cell_name(roof2) + ")";
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_two_string_kite(const Board& board, Step& out, std::string* detail) {
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];

        std::array<ConjPair, 9> row_pairs{};
        int n_rp = 0;
        for (uint8_t r = 0; r < 9; ++r) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t cell : ROWS[r]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    if (cnt < 2) pos[cnt] = cell;
                    ++cnt;
                }
            }
            if (cnt == 2) row_pairs[n_rp++] = {r, pos[0], pos[1]};
        }

        std::array<ConjPair, 9> col_pairs{};
        int n_cp = 0;
        for (uint8_t c = 0; c < 9; ++c) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t cell : COLS[c]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    if (cnt < 2) pos[cnt] = cell;
                    ++cnt;
                }
            }
            if (cnt == 2) col_pairs[n_cp++] = {c, pos[0], pos[1]};
        }

        for (int ri = 0; ri < n_rp; ++ri) {
            const auto [r, ra, rb] = row_pairs[ri];
            for (int ci = 0; ci < n_cp; ++ci) {
                const auto [c, ca, cb] = col_pairs[ci];
                if (ra == ca || ra == cb || rb == ca || rb == cb) continue;

                const std::array<std::pair<uint8_t, uint8_t>, 2> r_ord = {{{ra, rb}, {rb, ra}}};
                const std::array<std::pair<uint8_t, uint8_t>, 2> c_ord = {{{ca, cb}, {cb, ca}}};
                for (const auto [r_in, r_out] : r_ord) {
                    const uint8_t box_r = BOX[r_in];
                    for (const auto [c_in, c_out] : c_ord) {
                        if (box_r != BOX[c_in]) continue;
                        const CellMask targets = PEER_MASK[r_out] & PEER_MASK[c_out];
                        out.reset(Tech::TWO_STRING_KITE, 3);
                        targets.for_each([&](uint8_t t) {
                            if (board.values[t] == 0 && (board.cands[t] & bit)) {
                                out.eliminations.push_back({t, d});
                            }
                        });
                        if (!out.eliminations.empty()) {
                            if (detail != nullptr) {
                                *detail = "2-String Kite d=" + std::to_string(d) + " r" +
                                          std::to_string(r + 1) + "/c" + std::to_string(c + 1) +
                                          " (b" + std::to_string(box_r + 1) + ": " +
                                          cell_name(r_in) + "," + cell_name(c_in) + "; ends " +
                                          cell_name(r_out) + "," + cell_name(c_out) + ")";
                            }
                            return true;
                        }
                    }
                }
            }
        }
    }
    return false;
}

bool find_empty_rectangle(const Board& board, Step& out, std::string* detail) {
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];

        std::array<ConjPair, 9> row_pairs{};
        int n_rp = 0;
        for (uint8_t r = 0; r < 9; ++r) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t cell : ROWS[r]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    if (cnt < 2) pos[cnt] = cell;
                    ++cnt;
                }
            }
            if (cnt == 2) row_pairs[n_rp++] = {r, pos[0], pos[1]};
        }

        std::array<ConjPair, 9> col_pairs{};
        int n_cp = 0;
        for (uint8_t c = 0; c < 9; ++c) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t cell : COLS[c]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    if (cnt < 2) pos[cnt] = cell;
                    ++cnt;
                }
            }
            if (cnt == 2) col_pairs[n_cp++] = {c, pos[0], pos[1]};
        }

        for (uint8_t b = 0; b < 9; ++b) {
            std::array<uint8_t, 9> box_pos{};
            int n_bp = 0;
            for (uint8_t cell : BOXES[b]) {
                if (board.values[cell] == 0 && (board.cands[cell] & bit)) {
                    box_pos[n_bp++] = cell;
                }
            }
            if (n_bp < 2) continue;

            for (uint8_t er_row : BOX_ROWS[b]) {
                for (uint8_t er_col_u : BOX_COLS[b]) {
                    const uint8_t er_col = static_cast<uint8_t>(er_col_u - 9);
                    std::array<uint8_t, 2> row_arm{};
                    int n_row_arm = 0;
                    std::array<uint8_t, 2> col_arm{};
                    int n_col_arm = 0;
                    bool valid_er = true;
                    for (int i = 0; i < n_bp; ++i) {
                        uint8_t cell = box_pos[i];
                        bool on_r = (ROW[cell] == er_row);
                        bool on_c = (COL[cell] == er_col);
                        if (!(on_r || on_c)) {
                            valid_er = false;
                            break;
                        }
                        if (on_r && !on_c) row_arm[n_row_arm++] = cell;
                        else if (on_c && !on_r) col_arm[n_col_arm++] = cell;
                    }
                    if (!(valid_er && n_row_arm > 0 && n_col_arm > 0)) continue;

                    // Row conjugate pairs outside box b
                    for (int ri = 0; ri < n_rp; ++ri) {
                        const auto [pr, p0, p1] = row_pairs[ri];
                        if (pr == er_row || BOX[p0] == b || BOX[p1] == b) continue;
                        const std::array<std::pair<uint8_t, uint8_t>, 2> ord = {{{p0, p1}, {p1, p0}}};
                        for (const auto [p_in, p_out] : ord) {
                            if (COL[p_in] != er_col) continue;
                            const uint8_t target = static_cast<uint8_t>(er_row * 9 + COL[p_out]);
                            if (BOX[target] != b) {
                                if (board.values[target] == 0 && (board.cands[target] & bit)) {
                                    out.reset(Tech::EMPTY_RECTANGLE, 3);
                                    out.eliminations.push_back({target, d});
                                    if (detail != nullptr) {
                                        *detail = "Empty Rectangle d=" + std::to_string(d) + " b" +
                                                  std::to_string(b + 1) + " (r" + std::to_string(er_row + 1) +
                                                  ",c" + std::to_string(er_col + 1) + ") + r" +
                                                  std::to_string(pr + 1) + " (" + cell_name(p0) + "," +
                                                  cell_name(p1) + ")";
                                    }
                                    return true;
                                }
                            } else if (n_row_arm == 1 && target == row_arm[0]) {
                                const uint8_t arm_cell = row_arm[0];
                                out.reset(Tech::EMPTY_RECTANGLE, 3);
                                for (uint8_t c : COLS[COL[p_out]]) {
                                    if (c != arm_cell && c != p_out &&
                                        board.values[c] == 0 && (board.cands[c] & bit)) {
                                        out.eliminations.push_back({c, d});
                                    }
                                }
                                if (!out.eliminations.empty()) {
                                    if (detail != nullptr) {
                                        *detail = "Empty Rectangle d=" + std::to_string(d) + " b" +
                                                  std::to_string(b + 1) + " (r" + std::to_string(er_row + 1) +
                                                  ",c" + std::to_string(er_col + 1) + ") + r" +
                                                  std::to_string(pr + 1) + " (" + cell_name(p0) + "," +
                                                  cell_name(p1) + ")";
                                    }
                                    return true;
                                }
                            }
                        }
                    }

                    // Col conjugate pairs outside box b
                    for (int ci = 0; ci < n_cp; ++ci) {
                        const auto [pc, p0, p1] = col_pairs[ci];
                        if (pc == er_col || BOX[p0] == b || BOX[p1] == b) continue;
                        const std::array<std::pair<uint8_t, uint8_t>, 2> ord = {{{p0, p1}, {p1, p0}}};
                        for (const auto [p_in, p_out] : ord) {
                            if (ROW[p_in] != er_row) continue;
                            const uint8_t target = static_cast<uint8_t>(ROW[p_out] * 9 + er_col);
                            if (BOX[target] != b) {
                                if (board.values[target] == 0 && (board.cands[target] & bit)) {
                                    out.reset(Tech::EMPTY_RECTANGLE, 3);
                                    out.eliminations.push_back({target, d});
                                    if (detail != nullptr) {
                                        *detail = "Empty Rectangle d=" + std::to_string(d) + " b" +
                                                  std::to_string(b + 1) + " (r" + std::to_string(er_row + 1) +
                                                  ",c" + std::to_string(er_col + 1) + ") + c" +
                                                  std::to_string(pc + 1) + " (" + cell_name(p0) + "," +
                                                  cell_name(p1) + ")";
                                    }
                                    return true;
                                }
                            } else if (n_col_arm == 1 && target == col_arm[0]) {
                                const uint8_t arm_cell = col_arm[0];
                                out.reset(Tech::EMPTY_RECTANGLE, 3);
                                for (uint8_t c : ROWS[ROW[p_out]]) {
                                    if (c != arm_cell && c != p_out &&
                                        board.values[c] == 0 && (board.cands[c] & bit)) {
                                        out.eliminations.push_back({c, d});
                                    }
                                }
                                if (!out.eliminations.empty()) {
                                    if (detail != nullptr) {
                                        *detail = "Empty Rectangle d=" + std::to_string(d) + " b" +
                                                  std::to_string(b + 1) + " (r" + std::to_string(er_row + 1) +
                                                  ",c" + std::to_string(er_col + 1) + ") + c" +
                                                  std::to_string(pc + 1) + " (" + cell_name(p0) + "," +
                                                  cell_name(p1) + ")";
                                    }
                                    return true;
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    return false;
}

bool find_xy_wing(const Board& board, Step& out, std::string* detail) {
    for (uint8_t pivot = 0; pivot < kCells; ++pivot) {
        if (board.values[pivot] != 0 || popcount9(board.cands[pivot]) != 2) continue;
        const uint16_t mp = board.cands[pivot];

        std::array<uint8_t, 20> biv_peers{};
        int nb = 0;
        for (uint8_t c : PEERS[pivot]) {
            if (board.values[c] == 0 && popcount9(board.cands[c]) == 2) {
                biv_peers[nb++] = c;
            }
        }
        if (nb < 2) continue;

        for (int i = 0; i < nb; ++i) {
            const uint8_t w1 = biv_peers[i];
            const uint16_t m1 = board.cands[w1];
            if (m1 == mp) continue;
            for (int j = i + 1; j < nb; ++j) {
                const uint8_t w2 = biv_peers[j];
                const uint16_t m2 = board.cands[w2];
                if (m1 == m2 || m2 == mp) continue;
                if (popcount9(static_cast<uint16_t>(mp | m1 | m2)) != 3) continue;
                const uint16_t z_mask = static_cast<uint16_t>(m1 & m2);
                if (popcount9(z_mask) != 1 || (z_mask & mp) != 0) continue;

                const uint8_t z = lsb_digit(z_mask);
                const CellMask targets = PEER_MASK[w1] & PEER_MASK[w2];
                out.reset(Tech::XY_WING, 3);
                targets.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & z_mask)) {
                        out.eliminations.push_back({t, z});
                    }
                });
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        *detail = "XY-Wing z=" + std::to_string(z) + " pivot " + cell_name(pivot) +
                                  " wings " + cell_name(w1) + "," + cell_name(w2);
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_w_wing(const Board& board, Step& out, std::string* detail) {
    std::array<uint8_t, kCells> biv_cells{};
    int nb = 0;
    for (uint8_t c = 0; c < kCells; ++c) {
        if (board.values[c] == 0 && popcount9(board.cands[c]) == 2) {
            biv_cells[nb++] = c;
        }
    }
    if (nb < 2) return false;

    // Precompute conjugate pairs per digit across units 0..26
    std::array<std::array<ConjPair, 27>, 10> conj_by_digit{};
    std::array<int, 10> conj_cnt{};
    for (uint8_t d = 1; d <= 9; ++d) {
        const uint16_t bit = BIT[d];
        int cnt_pairs = 0;
        for (uint8_t u = 0; u < kUnits; ++u) {
            std::array<uint8_t, 2> pos{};
            int cnt = 0;
            for (uint8_t c : UNITS[u]) {
                if (board.values[c] == 0 && (board.cands[c] & bit)) {
                    if (cnt < 2) pos[cnt] = c;
                    ++cnt;
                }
            }
            if (cnt == 2) {
                conj_by_digit[d][cnt_pairs++] = {u, pos[0], pos[1]};
            }
        }
        conj_cnt[d] = cnt_pairs;
    }

    for (int i = 0; i < nb; ++i) {
        const uint8_t c1 = biv_cells[i];
        const uint16_t m = board.cands[c1];
        for (int j = i + 1; j < nb; ++j) {
            const uint8_t c2 = biv_cells[j];
            if (board.cands[c2] != m || PEER_MASK[c1].test(c2)) continue;
            const CellMask common_peers = PEER_MASK[c1] & PEER_MASK[c2];
            if (common_peers.none()) continue;

            const uint8_t a = lsb_digit(m);
            const uint8_t b = lsb_digit(static_cast<uint16_t>(m ^ BIT[a]));
            const std::array<std::pair<uint8_t, uint8_t>, 2> order = {{{a, b}, {b, a}}};

            for (const auto [link_d, elim_d] : order) {
                const uint16_t elim_bit = BIT[elim_d];
                out.reset(Tech::W_WING, 3);
                common_peers.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & elim_bit)) {
                        out.eliminations.push_back({t, elim_d});
                    }
                });
                if (out.eliminations.empty()) continue;

                for (int pi = 0; pi < conj_cnt[link_d]; ++pi) {
                    const auto [u, p1, p2] = conj_by_digit[link_d][pi];
                    if (p1 == c1 || p1 == c2 || p2 == c1 || p2 == c2) continue;
                    if ((PEER_MASK[c1].test(p1) && PEER_MASK[c2].test(p2)) ||
                        (PEER_MASK[c1].test(p2) && PEER_MASK[c2].test(p1))) {
                        if (detail != nullptr) {
                            *detail = "W-Wing {" + std::to_string(a) + "," + std::to_string(b) +
                                      "} (" + cell_name(c1) + "," + cell_name(c2) + ") linked on " +
                                      std::to_string(link_d) + " in " + unit_name(u) + " (" +
                                      cell_name(p1) + "," + cell_name(p2) + ") -> elim " +
                                      std::to_string(elim_d);
                        }
                        return true;
                    }
                }
            }
        }
    }
    return false;
}

bool find_xyz_wing(const Board& board, Step& out, std::string* detail) {
    for (uint8_t pivot = 0; pivot < kCells; ++pivot) {
        if (board.values[pivot] != 0 || popcount9(board.cands[pivot]) != 3) continue;
        const uint16_t mp = board.cands[pivot];

        std::array<uint8_t, 20> sub_biv{};
        int ns = 0;
        for (uint8_t c : PEERS[pivot]) {
            if (board.values[c] == 0 &&
                popcount9(board.cands[c]) == 2 &&
                (board.cands[c] & mp) == board.cands[c]) {
                sub_biv[ns++] = c;
            }
        }
        if (ns < 2) continue;

        for (int i = 0; i < ns; ++i) {
            const uint8_t w1 = sub_biv[i];
            const uint16_t m1 = board.cands[w1];
            for (int j = i + 1; j < ns; ++j) {
                const uint8_t w2 = sub_biv[j];
                const uint16_t m2 = board.cands[w2];
                if (m1 == m2) continue;
                const uint16_t z_mask = static_cast<uint16_t>(m1 & m2);
                const uint8_t z = lsb_digit(z_mask);
                const CellMask targets = PEER_MASK[pivot] & PEER_MASK[w1] & PEER_MASK[w2];
                out.reset(Tech::XYZ_WING, 3);
                targets.for_each([&](uint8_t t) {
                    if (board.values[t] == 0 && (board.cands[t] & z_mask)) {
                        out.eliminations.push_back({t, z});
                    }
                });
                if (!out.eliminations.empty()) {
                    if (detail != nullptr) {
                        *detail = "XYZ-Wing z=" + std::to_string(z) + " pivot " + cell_name(pivot) +
                                  " wings " + cell_name(w1) + "," + cell_name(w2);
                    }
                    return true;
                }
            }
        }
    }
    return false;
}

bool find_wxyz_wing(const Board& board, Step& out, std::string* detail) {
    for (uint8_t pivot = 0; pivot < kCells; ++pivot) {
        if (board.values[pivot] != 0) continue;
        const uint16_t mp = board.cands[pivot];
        const int pc = popcount9(mp);
        if (pc < 2 || pc > 4) continue;

        std::array<uint8_t, 20> wings{};
        int nw = 0;
        for (uint8_t w : PEERS[pivot]) {
            if (board.values[w] != 0) continue;
            const uint16_t mw = board.cands[w];
            const int wc = popcount9(mw);
            if (wc >= 2 && wc <= 4 && popcount9(static_cast<uint16_t>(mp | mw)) <= 4) {
                wings[nw++] = w;
            }
        }
        if (nw < 3) continue;

        const CellMask p_bit = CELL_BIT[pivot];
        for (int i = 0; i < nw - 2; ++i) {
            const uint8_t w1 = wings[i];
            const uint16_t m01 = static_cast<uint16_t>(mp | board.cands[w1]);
            const CellMask b1 = CELL_BIT[w1];
            for (int j = i + 1; j < nw - 1; ++j) {
                const uint8_t w2 = wings[j];
                const uint16_t m012 = static_cast<uint16_t>(m01 | board.cands[w2]);
                if (popcount9(m012) > 4) continue;
                const CellMask b2 = CELL_BIT[w2];
                for (int k = j + 1; k < nw; ++k) {
                    const uint8_t w3 = wings[k];
                    const uint16_t u_mask = static_cast<uint16_t>(m012 | board.cands[w3]);
                    if (popcount9(u_mask) != 4) continue;

                    const std::array<uint8_t, 4> quad = {pivot, w1, w2, w3};
                    int non_res_d = 0;
                    CellMask z_mask = CellMask::empty();

                    unsigned dm = u_mask;
                    while (dm != 0) {
                        const uint8_t d = static_cast<uint8_t>(std::countr_zero(dm) + 1);
                        dm &= (dm - 1);
                        const uint16_t d_bit = BIT[d];
                        CellMask d_cells = CellMask::empty();
                        for (uint8_t c : quad) {
                            if (board.cands[c] & d_bit) d_cells |= CELL_BIT[c];
                        }
                        bool is_non_res = false;
                        for (uint8_t c : quad) {
                            if (d_cells.test(c) && (d_cells & ~PEER_MASK[c] & ~CELL_BIT[c]).any()) {
                                is_non_res = true;
                                break;
                            }
                        }
                        if (is_non_res) {
                            if (non_res_d != 0) {
                                non_res_d = -1;
                                break;
                            }
                            non_res_d = d;
                            z_mask = d_cells;
                        }
                    }

                    if (non_res_d < 0) continue;

                    const CellMask quad_mask = p_bit | b1 | b2 | CELL_BIT[w3];
                    if (non_res_d == 0) {
                        // Locked (Type-0) WXYZ-Wing: all 4 digits restricted, but exclude
                        // single-unit Naked Quads (handled by find_naked_quad).
                        if ((ROW[pivot] == ROW[w1] && ROW[pivot] == ROW[w2] && ROW[pivot] == ROW[w3]) ||
                            (COL[pivot] == COL[w1] && COL[pivot] == COL[w2] && COL[pivot] == COL[w3]) ||
                            (BOX[pivot] == BOX[w1] && BOX[pivot] == BOX[w2] && BOX[pivot] == BOX[w3])) {
                            continue;
                        }
                        out.reset(Tech::XYZ_WING, 3);
                        for_each_digit(u_mask, [&](uint8_t d) {
                            const uint16_t d_bit = BIT[d];
                            CellMask target_mask = ALL_CELLS_MASK;
                            for (uint8_t c : quad) {
                                if (board.cands[c] & d_bit) target_mask &= PEER_MASK[c];
                            }
                            target_mask &= ~quad_mask;
                            if (target_mask.any()) {
                                target_mask.for_each([&](uint8_t t) {
                                    if (board.values[t] == 0 && (board.cands[t] & d_bit)) {
                                        out.eliminations.push_back({t, d});
                                    }
                                });
                            }
                        });
                        if (!out.eliminations.empty()) {
                            std::sort(
                                out.eliminations.begin(),
                                out.eliminations.end(),
                                [](CellDigit lhs, CellDigit rhs) {
                                    return lhs.cell != rhs.cell ? lhs.cell < rhs.cell
                                                                : lhs.digit < rhs.digit;
                                });
                            if (detail != nullptr) {
                                *detail = "Locked WXYZ-Wing pivot " + cell_name(pivot) +
                                          " wings " + cell_name(w1) + "," + cell_name(w2) + "," +
                                          cell_name(w3);
                            }
                            return true;
                        }
                        continue;
                    }

                    const uint8_t z = static_cast<uint8_t>(non_res_d);
                    const uint16_t z_bit = BIT[z];
                    CellMask target_mask = ALL_CELLS_MASK;
                    for (uint8_t c : quad) {
                        if (z_mask.test(c)) target_mask &= PEER_MASK[c];
                    }
                    target_mask &= ~quad_mask;
                    if (target_mask.none()) continue;

                    out.reset(Tech::XYZ_WING, 3);
                    target_mask.for_each([&](uint8_t t) {
                        if (board.values[t] == 0 && (board.cands[t] & z_bit)) {
                            out.eliminations.push_back({t, z});
                        }
                    });
                    if (!out.eliminations.empty()) {
                        if (detail != nullptr) {
                            *detail = "WXYZ-Wing z=" + std::to_string(z) + " pivot " +
                                      cell_name(pivot) + " wings " + cell_name(w1) + "," +
                                      cell_name(w2) + "," + cell_name(w3);
                        }
                        return true;
                    }
                }
            }
        }
    }
    return false;
}

bool find_bug_plus_one(const Board& board, Step& out, std::string* detail) {
    int trivalue = -1;
    for (uint8_t c = 0; c < kCells; ++c) {
        if (board.values[c] != 0) continue;
        const int pc = popcount9(board.cands[c]);
        if (pc == 2) continue;
        if (pc == 3 && trivalue == -1) {
            trivalue = static_cast<int>(c);
            continue;
        }
        return false;
    }
    if (trivalue == -1) return false;

    const uint8_t p = static_cast<uint8_t>(trivalue);
    const uint8_t p_row = CELL_UNITS[p][0];
    const uint8_t p_col = CELL_UNITS[p][1];
    const uint8_t p_box = CELL_UNITS[p][2];
    uint16_t d_star_bit = 0;

    for (uint8_t u = 0; u < 27; ++u) {
        uint16_t placed = 0;
        uint16_t seen1 = 0;
        uint16_t seen2 = 0;
        uint16_t seen3 = 0;
        uint16_t seen4 = 0;
        for (uint8_t c : UNITS[u]) {
            const uint8_t v = board.values[c];
            if (v != 0) {
                const uint16_t v_bit = BIT[v];
                if (placed & v_bit) return false;
                placed |= v_bit;
            } else {
                const uint16_t m = board.cands[c];
                seen4 |= static_cast<uint16_t>(seen3 & m);
                seen3 |= static_cast<uint16_t>(seen2 & m);
                seen2 |= static_cast<uint16_t>(seen1 & m);
                seen1 |= m;
            }
        }
        const uint16_t unplaced = static_cast<uint16_t>(kAllCands ^ placed);
        if (seen4 != 0 || seen1 != unplaced || seen2 != unplaced) return false;

        if (u == p_row || u == p_col || u == p_box) {
            if (popcount9(seen3) != 1) return false;
            if (d_star_bit == 0) {
                d_star_bit = seen3;
            } else if (d_star_bit != seen3) {
                return false;
            }
        } else if (seen3 != 0) {
            return false;
        }
    }

    if (d_star_bit == 0 || (board.cands[p] & d_star_bit) == 0) return false;

    const uint8_t d_star = lsb_digit(d_star_bit);
    out.reset(Tech::UNIQUE_RECTANGLE, 3);
    out.placements.push_back({p, d_star});
    if (detail != nullptr) {
        *detail = "BUG+1 " + cell_name(p) + "=" + std::to_string(d_star);
    }
    return true;
}

bool find_unique_rectangle(const Board& board, Step& out, std::string* detail) {
    const auto placed = compute_unit_placed_masks(board);
    if (find_ur_type1(board, placed, out, detail)) return true;
    if (find_ur_type2(board, placed, out, detail)) return true;
    if (find_ur_type3(board, placed, out, detail)) return true;
    if (find_ur_type4(board, placed, out, detail)) return true;
    if (find_ur_type5(board, placed, out, detail)) return true;
    if (find_ur_type6(board, placed, out, detail)) return true;
    if (find_hidden_ur(board, placed, out, detail)) return true;
    return find_unique_loop_6(board, placed, out, detail);
}

bool find_naked_quad(const Board& board, Step& out, std::string* detail) {
    return find_naked_subset(board, 4, out, detail);
}

bool find_hidden_quad(const Board& board, Step& out, std::string* detail) {
    return find_hidden_subset(board, 4, out, detail);
}

bool find_tier3(
    const Board& board,
    const ScorerConfig& cfg,
    Step& out,
    std::string* detail) {
    if (find_x_wing(board, out, detail)) return true;
    if (find_skyscraper(board, out, detail)) return true;
    if (find_two_string_kite(board, out, detail)) return true;
    if (find_empty_rectangle(board, out, detail)) return true;
    if (find_xy_wing(board, out, detail)) return true;
    if (find_w_wing(board, out, detail)) return true;
    if (find_xyz_wing(board, out, detail)) return true;
    if (find_swordfish(board, out, detail)) return true;
    if (find_finned_x_wing(board, out, detail)) return true;
    if (find_finned_swordfish(board, out, detail)) return true;
    if (find_jellyfish(board, out, detail)) return true;
    if (cfg.allow_uniqueness && find_bug_plus_one(board, out, detail)) return true;
    if (cfg.allow_uniqueness && find_unique_rectangle(board, out, detail)) return true;
    if (find_wxyz_wing(board, out, detail)) return true;
    if (find_naked_quad(board, out, detail)) return true;
    return find_hidden_quad(board, out, detail);
}

}  // namespace sudoku

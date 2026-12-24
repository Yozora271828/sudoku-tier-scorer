#pragma once

#include <array>
#include <cstdint>
#include <string>

#include "core/cell_mask.hpp"

namespace sudoku {

inline constexpr int kCells = 81;
inline constexpr int kUnits = 27;
inline constexpr uint16_t kAllCands = 0x1FFu;  // bits 0..8 represent digits 1..9

// Digit bitmasks indexed by digit 1..9 (BIT[0] == 0).
inline constexpr std::array<uint16_t, 10> BIT = {
    0u,
    1u << 0, 1u << 1, 1u << 2,
    1u << 3, 1u << 4, 1u << 5,
    1u << 6, 1u << 7, 1u << 8,
};

namespace detail {

consteval std::array<uint8_t, 81> make_row() {
    std::array<uint8_t, 81> out{};
    for (int i = 0; i < 81; ++i) out[i] = static_cast<uint8_t>(i / 9);
    return out;
}

consteval std::array<uint8_t, 81> make_col() {
    std::array<uint8_t, 81> out{};
    for (int i = 0; i < 81; ++i) out[i] = static_cast<uint8_t>(i % 9);
    return out;
}

consteval std::array<uint8_t, 81> make_box() {
    std::array<uint8_t, 81> out{};
    for (int i = 0; i < 81; ++i) {
        out[i] = static_cast<uint8_t>(((i / 9) / 3) * 3 + ((i % 9) / 3));
    }
    return out;
}

consteval std::array<std::array<uint8_t, 9>, 9> make_rows() {
    std::array<std::array<uint8_t, 9>, 9> out{};
    for (int r = 0; r < 9; ++r) {
        for (int c = 0; c < 9; ++c) {
            out[r][c] = static_cast<uint8_t>(r * 9 + c);
        }
    }
    return out;
}

consteval std::array<std::array<uint8_t, 9>, 9> make_cols() {
    std::array<std::array<uint8_t, 9>, 9> out{};
    for (int c = 0; c < 9; ++c) {
        for (int r = 0; r < 9; ++r) {
            out[c][r] = static_cast<uint8_t>(r * 9 + c);
        }
    }
    return out;
}

consteval std::array<std::array<uint8_t, 9>, 9> make_boxes() {
    std::array<std::array<uint8_t, 9>, 9> out{};
    for (int b = 0; b < 9; ++b) {
        int br = (b / 3) * 3;
        int bc = (b % 3) * 3;
        int k = 0;
        for (int dr = 0; dr < 3; ++dr) {
            for (int dc = 0; dc < 3; ++dc) {
                out[b][k++] = static_cast<uint8_t>((br + dr) * 9 + (bc + dc));
            }
        }
    }
    return out;
}

consteval std::array<std::array<uint8_t, 9>, 27> make_units() {
    std::array<std::array<uint8_t, 9>, 27> out{};
    auto rows = make_rows();
    auto cols = make_cols();
    auto boxes = make_boxes();
    for (int i = 0; i < 9; ++i) {
        out[i] = rows[i];
        out[9 + i] = cols[i];
        out[18 + i] = boxes[i];
    }
    return out;
}

consteval std::array<std::array<uint8_t, 3>, 81> make_cell_units() {
    std::array<std::array<uint8_t, 3>, 81> out{};
    auto row = make_row();
    auto col = make_col();
    auto box = make_box();
    for (int i = 0; i < 81; ++i) {
        out[i] = {row[i], static_cast<uint8_t>(9 + col[i]), static_cast<uint8_t>(18 + box[i])};
    }
    return out;
}

consteval std::array<uint32_t, 81> make_cell_unit_mask() {
    std::array<uint32_t, 81> out{};
    auto cu = make_cell_units();
    for (int i = 0; i < 81; ++i) {
        out[i] = (uint32_t{1} << cu[i][0]) | (uint32_t{1} << cu[i][1]) | (uint32_t{1} << cu[i][2]);
    }
    return out;
}

consteval std::array<std::array<uint8_t, 20>, 81> make_peers() {
    std::array<std::array<uint8_t, 20>, 81> out{};
    auto row = make_row();
    auto col = make_col();
    auto box = make_box();
    for (int i = 0; i < 81; ++i) {
        int k = 0;
        for (int j = 0; j < 81; ++j) {
            if (j != i && (row[j] == row[i] || col[j] == col[i] || box[j] == box[i])) {
                out[i][k++] = static_cast<uint8_t>(j);
            }
        }
    }
    return out;
}

consteval std::array<CellMask, 81> make_cell_bit() {
    std::array<CellMask, 81> out{};
    for (int i = 0; i < 81; ++i) {
        out[i] = CellMask::bit(static_cast<uint8_t>(i));
    }
    return out;
}

consteval std::array<CellMask, 81> make_peer_mask() {
    std::array<CellMask, 81> out{};
    auto peers = make_peers();
    for (int i = 0; i < 81; ++i) {
        CellMask m = CellMask::empty();
        for (uint8_t p : peers[i]) m.set(p);
        out[i] = m;
    }
    return out;
}

consteval std::array<CellMask, 27> make_unit_cell_masks() {
    std::array<CellMask, 27> out{};
    auto units = make_units();
    for (int u = 0; u < 27; ++u) {
        CellMask m = CellMask::empty();
        for (uint8_t c : units[u]) m.set(c);
        out[u] = m;
    }
    return out;
}

consteval std::array<std::array<uint8_t, 3>, 9> make_box_rows() {
    std::array<std::array<uint8_t, 3>, 9> out{};
    for (int b = 0; b < 9; ++b) {
        uint8_t br = static_cast<uint8_t>((b / 3) * 3);
        out[b] = {br, static_cast<uint8_t>(br + 1), static_cast<uint8_t>(br + 2)};
    }
    return out;
}

consteval std::array<std::array<uint8_t, 3>, 9> make_box_cols() {
    std::array<std::array<uint8_t, 3>, 9> out{};
    for (int b = 0; b < 9; ++b) {
        uint8_t bc = static_cast<uint8_t>(9 + (b % 3) * 3);
        out[b] = {bc, static_cast<uint8_t>(bc + 1), static_cast<uint8_t>(bc + 2)};
    }
    return out;
}

consteval std::array<std::array<std::array<uint8_t, 3>, 18>, 9> make_box_line_intersections() {
    std::array<std::array<std::array<uint8_t, 3>, 18>, 9> out{};
    auto boxes = make_boxes();
    auto units = make_units();
    for (int b = 0; b < 9; ++b) {
        for (int u = 0; u < 18; ++u) {
            int k = 0;
            for (uint8_t bc : boxes[b]) {
                for (uint8_t uc : units[u]) {
                    if (bc == uc) {
                        out[b][u][k++] = bc;
                        break;
                    }
                }
            }
        }
    }
    return out;
}

consteval std::array<std::array<uint8_t, 3>, 18> make_line_boxes() {
    std::array<std::array<uint8_t, 3>, 18> out{};
    auto box = make_box();
    auto units = make_units();
    for (int u = 0; u < 18; ++u) {
        int k = 0;
        for (int b = 0; b < 9; ++b) {
            bool hit = false;
            for (uint8_t c : units[u]) {
                if (box[c] == b) {
                    hit = true;
                    break;
                }
            }
            if (hit) out[u][k++] = static_cast<uint8_t>(b);
        }
    }
    return out;
}

// Generates all 486 valid 2-box Unique Rectangle quadruples in exact lexicographic
// (q0, q1, q2, q3) order matching python/tables.py: sorted(...).
// Iterating r1 -> c1 -> c2 -> r2 yields strictly ascending (r1*9+c1, r1*9+c2, r2*9+c1, r2*9+c2).
consteval std::array<std::array<uint8_t, 4>, 486> make_ur_rects() {
    std::array<std::array<uint8_t, 4>, 486> out{};
    int idx = 0;
    for (int r1 = 0; r1 < 9; ++r1) {
        for (int c1 = 0; c1 < 9; ++c1) {
            for (int c2 = c1 + 1; c2 < 9; ++c2) {
                bool same_stack = (c1 / 3) == (c2 / 3);
                for (int r2 = r1 + 1; r2 < 9; ++r2) {
                    bool same_band = (r1 / 3) == (r2 / 3);
                    if (same_band != same_stack) {
                        out[idx++] = {
                            static_cast<uint8_t>(r1 * 9 + c1),
                            static_cast<uint8_t>(r1 * 9 + c2),
                            static_cast<uint8_t>(r2 * 9 + c1),
                            static_cast<uint8_t>(r2 * 9 + c2),
                        };
                    }
                }
            }
        }
    }
    return out;
}

consteval bool verify_ur_rects_sorted(const std::array<std::array<uint8_t, 4>, 486>& rects) {
    for (int i = 0; i < 486; ++i) {
        const auto& r = rects[i];
        if (!(r[0] < r[1] && r[1] < r[2] && r[2] < r[3])) return false;
        if (i > 0) {
            const auto& prev = rects[i - 1];
            if (!(prev < r)) return false;
        }
    }
    return true;
}

}  // namespace detail

inline constexpr auto ROW = detail::make_row();
inline constexpr auto COL = detail::make_col();
inline constexpr auto BOX = detail::make_box();

inline constexpr auto ROWS = detail::make_rows();
inline constexpr auto COLS = detail::make_cols();
inline constexpr auto BOXES = detail::make_boxes();
inline constexpr auto UNITS = detail::make_units();

inline constexpr auto CELL_UNITS = detail::make_cell_units();
inline constexpr auto CELL_UNIT_MASK = detail::make_cell_unit_mask();
inline constexpr auto PEERS = detail::make_peers();

inline constexpr CellMask ALL_CELLS_MASK = CellMask::all();
inline constexpr auto CELL_BIT = detail::make_cell_bit();
inline constexpr auto PEER_MASK = detail::make_peer_mask();
inline constexpr auto UNIT_CELL_MASKS = detail::make_unit_cell_masks();

inline constexpr auto BOX_ROWS = detail::make_box_rows();
inline constexpr auto BOX_COLS = detail::make_box_cols();
inline constexpr auto BOX_LINE_INTERSECTIONS = detail::make_box_line_intersections();
inline constexpr auto LINE_BOXES = detail::make_line_boxes();

inline constexpr auto UR_RECTS = detail::make_ur_rects();
static_assert(detail::verify_ur_rects_sorted(UR_RECTS), "UR_RECTS must be strictly lexicographically sorted");

inline std::string cell_name(uint8_t cell) {
    return "r" + std::to_string(ROW[cell] + 1) + "c" + std::to_string(COL[cell] + 1);
}

inline std::string unit_name(uint8_t u) {
    if (u < 9) return "r" + std::to_string(u + 1);
    if (u < 18) return "c" + std::to_string(u - 9 + 1);
    return "b" + std::to_string(u - 18 + 1);
}

inline std::string node_name(uint16_t node) {
    uint8_t cell = static_cast<uint8_t>(node / 9);
    uint8_t digit = static_cast<uint8_t>((node % 9) + 1);
    return cell_name(cell) + "(" + std::to_string(digit) + ")";
}

}  // namespace sudoku

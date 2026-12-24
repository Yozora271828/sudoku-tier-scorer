#pragma once

#include <array>
#include <cstdint>
#include <span>

#include "core/tables.hpp"

namespace sudoku {

/// Stack-copyable 81-cell Sudoku board with 9-bit candidate bitmasks.
struct Board {
    std::array<uint8_t, kCells> values{};
    std::array<uint16_t, kCells> cands{};
    uint8_t empty_cells = kCells;

    static constexpr Board empty() noexcept {
        Board b{};
        b.values.fill(0);
        b.cands.fill(kAllCands);
        b.empty_cells = kCells;
        return b;
    }

    /// Construct a board from an 81-cell grid (0 = empty, 1..9 = digit).
    /// Returns false if any digit is out of range or clues conflict/create a contradiction.
    static bool from_grid(std::span<const uint8_t, kCells> grid, Board& out) noexcept {
        out = empty();
        for (uint8_t i = 0; i < kCells; ++i) {
            uint8_t v = grid[i];
            if (v > 9) return false;
            if (v != 0) {
                if (!out.place(i, v)) return false;
            }
        }
        return true;
    }

    /// Construct a board directly from explicit values and candidate masks (for unit tests).
    static bool from_candidates(
        std::span<const uint8_t, kCells> vals,
        std::span<const uint16_t, kCells> cms,
        Board& out) noexcept {
        uint8_t emp = 0;
        for (int i = 0; i < kCells; ++i) {
            if (vals[i] > 9 || cms[i] > kAllCands) return false;
            out.values[i] = vals[i];
            out.cands[i] = vals[i] == 0 ? cms[i] : 0u;
            if (vals[i] == 0) ++emp;
        }
        out.empty_cells = emp;
        return true;
    }

    /// Place digit (1..9) in cell (0..80) and clear it from all 20 peers (no cascading).
    /// Explicitly zeroes cands[cell] so candidate scans never read stale bits from filled cells.
    bool place(uint8_t cell, uint8_t digit) noexcept {
        const uint16_t bit = BIT[digit];
        const uint8_t cur = values[cell];
        if (cur != 0) {
            return cur == digit;
        }
        if ((cands[cell] & bit) == 0) {
            return false;
        }

        values[cell] = digit;
        cands[cell] = 0;
        --empty_cells;

        const uint16_t inv = static_cast<uint16_t>(kAllCands ^ bit);
        bool ok = true;
        for (uint8_t p : PEERS[cell]) {
            cands[p] &= inv;
            if (values[p] == 0 && cands[p] == 0) {
                ok = false;
            }
        }
        return ok;
    }

    /// Clear digit (1..9) from cell's candidates. Returns true if it was present.
    bool eliminate(uint8_t cell, uint8_t digit) noexcept {
        const uint16_t bit = BIT[digit];
        if (cands[cell] & bit) {
            cands[cell] &= static_cast<uint16_t>(kAllCands ^ bit);
            return true;
        }
        return false;
    }

    bool has_contradiction() const noexcept {
        for (int i = 0; i < kCells; ++i) {
            if (values[i] == 0 && cands[i] == 0) return true;
        }
        return false;
    }

    bool is_valid_solution() const noexcept {
        if (empty_cells != 0) return false;
        for (int u = 0; u < kUnits; ++u) {
            uint16_t seen = 0;
            for (uint8_t c : UNITS[u]) {
                uint8_t v = values[c];
                if (v < 1 || v > 9) return false;
                seen |= BIT[v];
            }
            if (seen != kAllCands) return false;
        }
        return true;
    }
};

}  // namespace sudoku

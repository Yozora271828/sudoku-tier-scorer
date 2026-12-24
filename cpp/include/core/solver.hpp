#pragma once

#include <array>
#include <cstdint>
#include <span>

#include "core/tables.hpp"

namespace sudoku {

/// Count valid solutions to `grid`, stopping once `limit` solutions are found.
int count_solutions(std::span<const uint8_t, kCells> grid, int limit = 2) noexcept;

/// Solve `grid` and write the unique solution to `out_solution`.
/// Returns true iff the puzzle has exactly 1 valid solution.
bool solve_unique(
    std::span<const uint8_t, kCells> grid,
    std::array<uint8_t, kCells>& out_solution) noexcept;

}  // namespace sudoku

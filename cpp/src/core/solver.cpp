#include "core/solver.hpp"

#include "core/cell_mask.hpp"

namespace sudoku {
namespace {

struct SolverState {
    std::array<uint8_t, kCells> values{};
    std::array<uint16_t, kCells> cands{};
    uint8_t empty_cells = kCells;
};

struct CellDigitPair {
    uint8_t cell;
    uint8_t digit;
};

bool assign_and_propagate(SolverState& st, uint8_t init_cell, uint8_t init_digit) noexcept {
    std::array<CellDigitPair, kCells * 2> stack{};
    int top = 0;
    stack[top++] = {init_cell, init_digit};

    while (top > 0) {
        const auto [c, d] = stack[--top];
        const uint16_t bit = BIT[d];
        const uint8_t cur = st.values[c];
        if (cur != 0) {
            if (cur != d) return false;
            continue;
        }
        if ((st.cands[c] & bit) == 0) return false;

        st.values[c] = d;
        st.cands[c] = 0;
        --st.empty_cells;

        const uint16_t inv = static_cast<uint16_t>(kAllCands ^ bit);
        for (uint8_t p : PEERS[c]) {
            uint16_t pm = st.cands[p];
            if (pm & bit) {
                pm &= inv;
                st.cands[p] = pm;
                if (st.values[p] == 0) {
                    if (pm == 0) return false;
                    if (popcount9(pm) == 1) {
                        stack[top++] = {p, lsb_digit(pm)};
                    }
                }
            }
        }
    }
    return true;
}

bool propagate_singles(SolverState& st) noexcept {
    bool changed = true;
    while (changed && st.empty_cells > 0) {
        changed = false;

        // Naked singles pass
        for (uint8_t i = 0; i < kCells; ++i) {
            if (st.values[i] == 0) {
                uint16_t m = st.cands[i];
                if (m == 0) return false;
                if (popcount9(m) == 1) {
                    uint8_t d = lsb_digit(m);
                    st.values[i] = d;
                    st.cands[i] = 0;
                    --st.empty_cells;
                    const uint16_t inv = static_cast<uint16_t>(kAllCands ^ m);
                    for (uint8_t p : PEERS[i]) {
                        uint16_t pm = st.cands[p];
                        if (pm & m) {
                            pm &= inv;
                            st.cands[p] = pm;
                            if (st.values[p] == 0 && pm == 0) return false;
                        }
                    }
                    changed = true;
                }
            }
        }

        if (st.empty_cells == 0) return true;

        // Hidden singles pass (bit-parallel per unit)
        for (int u = 0; u < kUnits; ++u) {
            const auto& unit = UNITS[u];
            uint16_t placed = 0;
            uint16_t at_least_one = 0;
            uint16_t at_least_two = 0;
            for (uint8_t c : unit) {
                uint8_t v = st.values[c];
                if (v != 0) {
                    placed |= BIT[v];
                } else {
                    uint16_t m = st.cands[c];
                    if (m == 0) return false;
                    at_least_two |= (at_least_one & m);
                    at_least_one |= m;
                }
            }
            const uint16_t missing = static_cast<uint16_t>(kAllCands ^ placed);
            if ((at_least_one & missing) != missing) return false;
            const uint16_t singles = static_cast<uint16_t>(missing & (kAllCands ^ at_least_two));
            if (singles != 0) {
                bool ok = true;
                for_each_digit(singles, [&](uint8_t d) {
                    if (!ok) return;
                    const uint16_t bit = BIT[d];
                    int target = -1;
                    for (uint8_t c : unit) {
                        if (st.values[c] == 0 && (st.cands[c] & bit)) {
                            target = c;
                            break;
                        }
                    }
                    if (target == -1) {
                        ok = false;
                        return;
                    }
                    st.values[target] = d;
                    st.cands[target] = 0;
                    --st.empty_cells;
                    const uint16_t inv = static_cast<uint16_t>(kAllCands ^ bit);
                    for (uint8_t p : PEERS[target]) {
                        uint16_t pm = st.cands[p];
                        if (pm & bit) {
                            pm &= inv;
                            st.cands[p] = pm;
                            if (st.values[p] == 0 && pm == 0) {
                                ok = false;
                                return;
                            }
                        }
                    }
                    changed = true;
                });
                if (!ok) return false;
            }
        }
    }
    return true;
}

void search(
    SolverState st,
    int limit,
    int& count,
    std::array<uint8_t, kCells>* first_solution) noexcept {
    if (!propagate_singles(st)) return;
    if (st.empty_cells == 0) {
        if (count == 0 && first_solution != nullptr) {
            *first_solution = st.values;
        }
        ++count;
        return;
    }

    int best_cell = -1;
    int best_cnt = 10;
    for (int i = 0; i < kCells; ++i) {
        if (st.values[i] == 0) {
            int cnt = popcount9(st.cands[i]);
            if (cnt == 0) return;
            if (cnt < best_cnt) {
                best_cnt = cnt;
                best_cell = i;
                if (cnt == 2) break;
            }
        }
    }

    const uint16_t mask = st.cands[best_cell];
    for_each_digit(mask, [&](uint8_t d) {
        if (count >= limit) return;
        SolverState next = st;
        if (assign_and_propagate(next, static_cast<uint8_t>(best_cell), d)) {
            search(next, limit, count, first_solution);
        }
    });
}

bool init_solver_state(std::span<const uint8_t, kCells> grid, SolverState& out) noexcept {
    out.values.fill(0);
    out.cands.fill(kAllCands);
    out.empty_cells = kCells;
    for (uint8_t i = 0; i < kCells; ++i) {
        uint8_t v = grid[i];
        if (v > 9) return false;
        if (v != 0) {
            if (!assign_and_propagate(out, i, v)) return false;
        }
    }
    return true;
}

}  // namespace

int count_solutions(std::span<const uint8_t, kCells> grid, int limit) noexcept {
    if (limit <= 0) return 0;
    SolverState st{};
    if (!init_solver_state(grid, st)) return 0;
    int count = 0;
    search(st, limit, count, nullptr);
    return count;
}

bool solve_unique(
    std::span<const uint8_t, kCells> grid,
    std::array<uint8_t, kCells>& out_solution) noexcept {
    SolverState st{};
    if (!init_solver_state(grid, st)) return false;
    int count = 0;
    search(st, 2, count, &out_solution);
    return count == 1;
}

}  // namespace sudoku

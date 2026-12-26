#include "scorer/tier4.hpp"

#include <algorithm>
#include <bit>
#include <cassert>
#include <utility>

namespace sudoku {
namespace {

/// Stack-allocated deduplicating elimination accumulator emitting strictly ascending (cell, digit).
struct ElimBuffer {
    CellMask touched{};
    std::array<uint16_t, kCells> cands{};

    void clear() noexcept { touched = CellMask::empty(); }
    bool any() const noexcept { return touched.any(); }

    void add(uint8_t cell, uint8_t digit) noexcept {
        if (!touched.test(cell)) {
            touched.set(cell);
            cands[cell] = BIT[digit];
        } else {
            cands[cell] |= BIT[digit];
        }
    }

    void add_mask(uint8_t cell, uint16_t dmask) noexcept {
        if (dmask == 0) return;
        if (!touched.test(cell)) {
            touched.set(cell);
            cands[cell] = dmask;
        } else {
            cands[cell] |= dmask;
        }
    }

    void add_cells_digit(CellMask cells, uint8_t digit) noexcept {
        cells.for_each([&](uint8_t c) { add(c, digit); });
    }

    void flush(Step& step) const noexcept {
        step.eliminations.clear();
        touched.for_each([&](uint8_t c) {
            for_each_digit(cands[c], [&](uint8_t d) {
                step.eliminations.push_back(CellDigit{c, d});
            });
        });
    }
};

std::string format_elims(const Step& step) {
    std::string out;
    for (std::size_t i = 0; i < step.eliminations.size(); ++i) {
        if (i > 0) out += ", ";
        out += cell_name(step.eliminations[i].cell);
        out += "!=";
        out += std::to_string(step.eliminations[i].digit);
    }
    return out;
}

std::string format_cells_csv(const uint8_t* cells, uint8_t count) {
    std::string out;
    for (uint8_t i = 0; i < count; ++i) {
        if (i > 0) out += ',';
        out += cell_name(cells[i]);
    }
    return out;
}

std::string format_chain_path(const SmallVec<uint16_t, 32>& path, bool closed) {
    std::string out = node_name(path[0]);
    for (std::size_t i = 1; i < path.size(); ++i) {
        out += (i % 2 == 1) ? " = " : " - ";
        out += node_name(path[i]);
    }
    if (closed) {
        out += " - ";
        out += node_name(path[0]);
    }
    return out;
}

std::string format_group_node(const GroupedDigitGraph& g, uint8_t idx) {
    if (g.node_size[idx] == 1) {
        return cell_name(g.node_cells[idx][0]);
    }
    std::string out = "[";
    for (uint8_t i = 0; i < g.node_size[idx]; ++i) {
        if (i > 0) out += '/';
        out += cell_name(g.node_cells[idx][i]);
    }
    out += ']';
    return out;
}

std::string format_grouped_chain_path(
    const GroupedDigitGraph& g,
    const SmallVec<uint16_t, 32>& path,
    bool closed) {
    std::string out = format_group_node(g, static_cast<uint8_t>(path[0]));
    for (std::size_t i = 1; i < path.size(); ++i) {
        out += (i % 2 == 1) ? " = " : " - ";
        out += format_group_node(g, static_cast<uint8_t>(path[i]));
    }
    if (closed) {
        out += " - ";
        out += format_group_node(g, static_cast<uint8_t>(path[0]));
    }
    return out;
}

void reconstruct_path(
    uint16_t t,
    const std::array<int16_t, kChainNodes>& parent_on,
    const std::array<int16_t, kChainNodes>& parent_off,
    int depth,
    SmallVec<uint16_t, 32>& out_path) noexcept {
    out_path.clear();
    out_path.push_back(t);
    int16_t cur = static_cast<int16_t>(t);
    bool is_on = true;
    for (int step = 0; step < depth; ++step) {
        cur = is_on ? parent_on[static_cast<std::size_t>(cur)]
                    : parent_off[static_cast<std::size_t>(cur)];
        assert(cur >= 0);
        out_path.push_back(static_cast<uint16_t>(cur));
        is_on = !is_on;
    }
    std::reverse(out_path.begin(), out_path.end());
}

bool is_simple_path(const SmallVec<uint16_t, 32>& path) noexcept {
    const std::size_t n = path.size();
    for (std::size_t i = 0; i < n; ++i) {
        for (std::size_t j = i + 1; j < n; ++j) {
            if (path[i] == path[j]) return false;
        }
    }
    return true;
}

bool is_weak_link_geom(
    const LinkGraph& graph,
    ChainMode mode,
    uint16_t s,
    uint16_t t) noexcept {
    const uint8_t cs = static_cast<uint8_t>(s / 9);
    const uint8_t ds0 = static_cast<uint8_t>(s % 9);
    const uint8_t ct = static_cast<uint8_t>(t / 9);
    const uint8_t dt0 = static_cast<uint8_t>(t % 9);

    if (mode == ChainMode::X_CHAIN) {
        return ds0 == dt0 && PEER_MASK[cs].test(ct);
    }
    if (mode == ChainMode::XY_CHAIN) {
        return ds0 == dt0 && PEER_MASK[cs].test(ct) &&
               graph.is_bivalue_cell[cs] != 0 && graph.is_bivalue_cell[ct] != 0;
    }
    // AIC: same cell (different digit) OR same digit peer cells
    if (cs == ct) return ds0 != dt0;
    return ds0 == dt0 && PEER_MASK[cs].test(ct);
}

void add_pair_eliminations(
    const Board& board,
    const LinkGraph& graph,
    ChainMode mode,
    uint16_t a,
    uint16_t b,
    ElimBuffer& buf) noexcept {
    const uint8_t ca = static_cast<uint8_t>(a / 9);
    const uint8_t da = static_cast<uint8_t>((a % 9) + 1);
    const uint8_t cb = static_cast<uint8_t>(b / 9);
    const uint8_t db = static_cast<uint8_t>((b % 9) + 1);

    if (mode != ChainMode::AIC) {
        if (da != db) return;
        const CellMask target =
            PEER_MASK[ca] & PEER_MASK[cb] & graph.cand_cells_mask[da] &
            ~(CELL_BIT[ca] | CELL_BIT[cb]);
        if (target.any()) {
            buf.add_cells_digit(target, da);
        }
        return;
    }

    // AIC: exact bitmask equivalent of (weak_all_set[a] & weak_all_set[b]) \ {a, b}
    if (da == db) {
        if (ca == cb) return;
        const CellMask target =
            PEER_MASK[ca] & PEER_MASK[cb] & graph.cand_cells_mask[da] &
            ~(CELL_BIT[ca] | CELL_BIT[cb]);
        if (target.any()) {
            buf.add_cells_digit(target, da);
        }
    } else if (ca == cb) {
        const uint16_t rem =
            static_cast<uint16_t>(board.cands[ca] & ~(BIT[da] | BIT[db]));
        if (rem != 0) {
            buf.add_mask(ca, rem);
        }
    } else if (PEER_MASK[ca].test(cb)) {
        if ((board.cands[ca] & BIT[db]) != 0) {
            buf.add(ca, db);
        }
        if ((board.cands[cb] & BIT[da]) != 0) {
            buf.add(cb, da);
        }
    }
}

inline constexpr int kCnlDfsBudget = 512;

/// Compact 768-bit node bitset (covers all 729 chain nodes and 135 grouped nodes).
struct NodeBitset {
    std::array<uint64_t, 12> words{};

    void clear() noexcept { words.fill(0); }
    bool test(uint16_t idx) const noexcept {
        return ((words[idx >> 6] >> (idx & 63)) & uint64_t{1}) != 0;
    }
    void set(uint16_t idx) noexcept {
        words[idx >> 6] |= (uint64_t{1} << (idx & 63));
    }
    void reset(uint16_t idx) noexcept {
        words[idx >> 6] &= ~(uint64_t{1} << (idx & 63));
    }
};

/// Deterministic ascending-order backward DFS in the BFS layer DAG to find a simple
/// alternating path [s, ..., t] of exact odd length `depth` whose closed ring yields
/// non-empty eliminations (bounded by kCnlDfsBudget = 512).
template <typename StrongIterFn, typename WeakIterFn, typename EvalRingFn>
bool find_simple_ring_path(
    uint16_t s,
    uint16_t t,
    int depth,
    uint32_t epoch,
    const Tier4Workspace& ws,
    StrongIterFn&& for_each_strong,
    WeakIterFn&& for_each_weak,
    EvalRingFn&& eval_ring,
    SmallVec<uint16_t, 32>& out_path) noexcept {
    std::array<uint16_t, 32> path{};
    path[static_cast<std::size_t>(depth)] = t;
    NodeBitset used{};
    used.set(t);
    int budget = kCnlDfsBudget;

    auto dfs = [&](auto& self, int k, uint16_t cur) noexcept -> bool {
        if (k == 1) {
            bool has_s = false;
            for_each_strong(cur, [&](uint16_t u) noexcept {
                if (u == s) has_s = true;
            });
            if (has_s) {
                path[0] = s;
                out_path.clear();
                for (int i = 0; i <= depth; ++i) {
                    out_path.push_back(path[static_cast<std::size_t>(i)]);
                }
                if (eval_ring(out_path)) {
                    return true;
                }
            }
            return false;
        }

        if (budget <= 0) return false;
        --budget;

        const int target_layer = k - 1;
        bool found = false;
        if ((k & 1) != 0) {
            for_each_strong(cur, [&](uint16_t u) noexcept {
                if (found) return;
                if (ws.visited_off[u] == epoch && ws.dist_off[u] == target_layer && !used.test(u)) {
                    used.set(u);
                    path[static_cast<std::size_t>(target_layer)] = u;
                    if (self(self, target_layer, u)) {
                        found = true;
                        return;
                    }
                    used.reset(u);
                }
            });
        } else {
            for_each_weak(cur, [&](uint16_t v) noexcept {
                if (found) return;
                if (ws.visited_on[v] == epoch && ws.dist_on[v] == target_layer && !used.test(v)) {
                    used.set(v);
                    path[static_cast<std::size_t>(target_layer)] = v;
                    if (self(self, target_layer, v)) {
                        found = true;
                        return;
                    }
                    used.reset(v);
                }
            });
        }
        return found;
    };

    return dfs(dfs, depth, t);
}

void merge_sorted_unique(
    const SmallVec<uint16_t, kChainNodes>& a,
    const SmallVec<uint16_t, kChainNodes>& b,
    SmallVec<uint16_t, kChainNodes>& dst) noexcept {
    dst.clear();
    std::size_t ia = 0;
    std::size_t ib = 0;
    while (ia < a.size() && ib < b.size()) {
        if (a[ia] < b[ib]) {
            dst.push_back(a[ia++]);
        } else {
            dst.push_back(b[ib++]);
        }
    }
    while (ia < a.size()) dst.push_back(a[ia++]);
    while (ib < b.size()) dst.push_back(b[ib++]);
}

void compute_continuous_loop_elims(
    const Board& board,
    const LinkGraph& graph,
    ChainMode mode,
    const SmallVec<uint16_t, 32>& path,
    ElimBuffer& buf) noexcept {
    buf.clear();
    const std::size_t n = path.size();
    for (std::size_t idx = 1; idx < n; idx += 2) {
        const uint16_t a = path[idx];
        const uint16_t b = path[(idx + 1) % n];
        add_pair_eliminations(board, graph, mode, a, b, buf);
    }
}

}  // namespace

void ensure_link_graph(const Board& board, Tier4Workspace& ws) noexcept {
    if (ws.has_graph) return;

    LinkGraph& g = ws.graph;
    g.cand_cells_mask.fill(CellMask::empty());
    g.is_bivalue_cell.fill(0);
    g.strong_cell_deg.fill(0);
    g.strong_unit_deg.fill(0);
    g.strong_all_deg.fill(0);
    g.weak_peer_deg.fill(0);
    g.weak_biv_deg.fill(0);
    g.weak_all_deg.fill(0);

    // 1. Candidate cell masks, bivalue flags, and cell-level strong links
    for (uint8_t c = 0; c < kCells; ++c) {
        if (board.values[c] != 0) continue;
        const uint16_t cm = board.cands[c];
        const int cnt = popcount9(cm);
        const bool biv = (cnt == 2);
        g.is_bivalue_cell[c] = biv ? 1 : 0;

        for_each_digit(cm, [&](uint8_t d) { g.cand_cells_mask[d].set(c); });

        if (biv) {
            const uint8_t d1 = lsb_digit(cm);
            const uint8_t d2 = lsb_digit(static_cast<uint16_t>(cm ^ BIT[d1]));
            const uint16_t u1 = static_cast<uint16_t>(c * 9 + (d1 - 1));
            const uint16_t u2 = static_cast<uint16_t>(c * 9 + (d2 - 1));
            g.strong_cell[u1][0] = u2;
            g.strong_cell_deg[u1] = 1;
            g.strong_cell[u2][0] = u1;
            g.strong_cell_deg[u2] = 1;
        }
    }

    // 2. Unit-level strong links (conjugate pairs: exactly 2 cells for digit d in a unit)
    for (int u_idx = 0; u_idx < kUnits; ++u_idx) {
        const auto& unit = UNITS[u_idx];
        for (uint8_t d = 1; d <= 9; ++d) {
            const uint16_t bit = BIT[d];
            uint8_t c1 = 0;
            uint8_t c2 = 0;
            int cnt = 0;
            for (uint8_t c : unit) {
                if (board.values[c] == 0 && (board.cands[c] & bit) != 0) {
                    if (cnt == 0) {
                        c1 = c;
                    } else if (cnt == 1) {
                        c2 = c;
                    }
                    ++cnt;
                    if (cnt > 2) break;
                }
            }
            if (cnt == 2) {
                const uint16_t n1 = static_cast<uint16_t>(c1 * 9 + (d - 1));
                const uint16_t n2 = static_cast<uint16_t>(c2 * 9 + (d - 1));
                auto add_unit_edge = [&](uint16_t from, uint16_t to) noexcept {
                    uint8_t& deg = g.strong_unit_deg[from];
                    for (uint8_t k = 0; k < deg; ++k) {
                        if (g.strong_unit[from][k] == to) return;
                    }
                    assert(deg < 4);
                    g.strong_unit[from][deg++] = to;
                };
                add_unit_edge(n1, n2);
                add_unit_edge(n2, n1);
            }
        }
    }

    // Sort strong_unit and build sorted strong_all = strong_cell U strong_unit
    for (int u = 0; u < kChainNodes; ++u) {
        const uint8_t su_deg = g.strong_unit_deg[u];
        if (su_deg > 1) {
            std::sort(g.strong_unit[u].begin(), g.strong_unit[u].begin() + su_deg);
        }
        const uint8_t sc_deg = g.strong_cell_deg[u];
        if (sc_deg == 0) {
            for (uint8_t k = 0; k < su_deg; ++k) g.strong_all[u][k] = g.strong_unit[u][k];
            g.strong_all_deg[u] = su_deg;
        } else {
            // Merge 1 element (strong_cell[u][0]) with sorted strong_unit[u] (disjoint since same cell vs diff cell)
            const uint16_t sc = g.strong_cell[u][0];
            uint8_t out_deg = 0;
            bool inserted = false;
            for (uint8_t k = 0; k < su_deg; ++k) {
                if (!inserted && sc < g.strong_unit[u][k]) {
                    assert(out_deg < 4);
                    g.strong_all[u][out_deg++] = sc;
                    inserted = true;
                }
                assert(out_deg < 4);
                g.strong_all[u][out_deg++] = g.strong_unit[u][k];
            }
            if (!inserted) {
                assert(out_deg < 4);
                g.strong_all[u][out_deg++] = sc;
            }
            g.strong_all_deg[u] = out_deg;
        }
    }

    // 3. Peer-level same-digit weak links + merged weak_all = weak_cell U weak_peer
    for (uint8_t c = 0; c < kCells; ++c) {
        if (board.values[c] != 0) continue;
        const uint16_t cm = board.cands[c];
        const bool c_biv = (g.is_bivalue_cell[c] != 0);

        for_each_digit(cm, [&](uint8_t d) {
            const uint16_t bit = BIT[d];
            const uint16_t u = static_cast<uint16_t>(c * 9 + (d - 1));

            // PEERS[c] is strictly ascending 0..80 -> weak_peer[u] and weak_biv[u] are strictly ascending
            uint8_t wp_deg = 0;
            uint8_t wb_deg = 0;
            for (uint8_t p : PEERS[c]) {
                if (board.values[p] == 0 && (board.cands[p] & bit) != 0) {
                    const uint16_t v = static_cast<uint16_t>(p * 9 + (d - 1));
                    assert(wp_deg < 20);
                    g.weak_peer[u][wp_deg++] = v;
                    if (c_biv && g.is_bivalue_cell[p] != 0) {
                        assert(wb_deg < 20);
                        g.weak_biv[u][wb_deg++] = v;
                    }
                }
            }
            g.weak_peer_deg[u] = wp_deg;
            g.weak_biv_deg[u] = wb_deg;

            // Collect same-cell weak neighbors (strictly ascending, all in [c*9 .. c*9+8])
            SmallVec<uint16_t, 8> wcell{};
            for_each_digit(static_cast<uint16_t>(cm ^ bit), [&](uint8_t d2) {
                wcell.push_back(static_cast<uint16_t>(c * 9 + (d2 - 1)));
            });

            // 2-way merge of disjoint sorted lists wcell and weak_peer[u]
            uint8_t wa_deg = 0;
            std::size_t ia = 0;
            uint8_t ib = 0;
            while (ia < wcell.size() && ib < wp_deg) {
                assert(wa_deg < 28);
                if (wcell[ia] < g.weak_peer[u][ib]) {
                    g.weak_all[u][wa_deg++] = wcell[ia++];
                } else {
                    g.weak_all[u][wa_deg++] = g.weak_peer[u][ib++];
                }
            }
            while (ia < wcell.size()) {
                assert(wa_deg < 28);
                g.weak_all[u][wa_deg++] = wcell[ia++];
            }
            while (ib < wp_deg) {
                assert(wa_deg < 28);
                g.weak_all[u][wa_deg++] = g.weak_peer[u][ib++];
            }
            g.weak_all_deg[u] = wa_deg;
        });
    }

    ws.has_graph = true;
}

void ensure_als_list(const Board& board, Tier4Workspace& ws) {
    if (ws.has_als) return;

    ws.raw_als.clear();
    ws.als_list.clear();

    for (int u_idx = 0; u_idx < kUnits; ++u_idx) {
        const auto& unit = UNITS[u_idx];
        SmallVec<uint8_t, 9> empty_u{};
        for (uint8_t c : unit) {
            if (board.values[c] == 0) empty_u.push_back(c);
        }
        const int n_empty = static_cast<int>(empty_u.size());
        if (n_empty < 2) continue;

        const int max_k = std::min(4, n_empty - 1);
        for (int k = 1; k <= max_k; ++k) {
            SmallVec<uint8_t, 9> elig{};
            for (uint8_t c : empty_u) {
                if (popcount9(board.cands[c]) <= k + 1) {
                    elig.push_back(c);
                }
            }
            const int ne = static_cast<int>(elig.size());
            if (ne < k) continue;
            const int target_cands = k + 1;

            auto emit = [&](uint8_t c0, uint8_t c1, uint8_t c2, uint8_t c3, uint16_t u_mask) {
                const uint64_t key =
                    (static_cast<uint64_t>(k) << 32) |
                    (static_cast<uint64_t>(c0) << 24) |
                    (static_cast<uint64_t>(c1) << 16) |
                    (static_cast<uint64_t>(c2) << 8) |
                    static_cast<uint64_t>(c3);
                ws.raw_als.push_back(RawAlsEntry{key, u_mask});
            };

            if (k == 1) {
                for (int i0 = 0; i0 < ne; ++i0) {
                    const uint8_t c0 = elig[static_cast<std::size_t>(i0)];
                    const uint16_t m0 = board.cands[c0];
                    if (popcount9(m0) == 2) emit(c0, 0, 0, 0, m0);
                }
            } else if (k == 2) {
                for (int i0 = 0; i0 < ne; ++i0) {
                    const uint8_t c0 = elig[static_cast<std::size_t>(i0)];
                    const uint16_t m0 = board.cands[c0];
                    for (int i1 = i0 + 1; i1 < ne; ++i1) {
                        const uint8_t c1 = elig[static_cast<std::size_t>(i1)];
                        const uint16_t m1 = static_cast<uint16_t>(m0 | board.cands[c1]);
                        if (popcount9(m1) == target_cands) emit(c0, c1, 0, 0, m1);
                    }
                }
            } else if (k == 3) {
                for (int i0 = 0; i0 < ne; ++i0) {
                    const uint8_t c0 = elig[static_cast<std::size_t>(i0)];
                    const uint16_t m0 = board.cands[c0];
                    for (int i1 = i0 + 1; i1 < ne; ++i1) {
                        const uint8_t c1 = elig[static_cast<std::size_t>(i1)];
                        const uint16_t m1 = static_cast<uint16_t>(m0 | board.cands[c1]);
                        if (popcount9(m1) > target_cands) continue;
                        for (int i2 = i1 + 1; i2 < ne; ++i2) {
                            const uint8_t c2 = elig[static_cast<std::size_t>(i2)];
                            const uint16_t m2 = static_cast<uint16_t>(m1 | board.cands[c2]);
                            if (popcount9(m2) == target_cands) emit(c0, c1, c2, 0, m2);
                        }
                    }
                }
            } else {  // k == 4
                for (int i0 = 0; i0 < ne; ++i0) {
                    const uint8_t c0 = elig[static_cast<std::size_t>(i0)];
                    const uint16_t m0 = board.cands[c0];
                    for (int i1 = i0 + 1; i1 < ne; ++i1) {
                        const uint8_t c1 = elig[static_cast<std::size_t>(i1)];
                        const uint16_t m1 = static_cast<uint16_t>(m0 | board.cands[c1]);
                        if (popcount9(m1) > target_cands) continue;
                        for (int i2 = i1 + 1; i2 < ne; ++i2) {
                            const uint8_t c2 = elig[static_cast<std::size_t>(i2)];
                            const uint16_t m2 = static_cast<uint16_t>(m1 | board.cands[c2]);
                            if (popcount9(m2) > target_cands) continue;
                            for (int i3 = i2 + 1; i3 < ne; ++i3) {
                                const uint8_t c3 = elig[static_cast<std::size_t>(i3)];
                                const uint16_t m3 = static_cast<uint16_t>(m2 | board.cands[c3]);
                                if (popcount9(m3) == target_cands) emit(c0, c1, c2, c3, m3);
                            }
                        }
                    }
                }
            }
        }
    }

    // Sort and deduplicate in exact (len(cells), cells) canonical order
    std::sort(
        ws.raw_als.begin(),
        ws.raw_als.end(),
        [](const RawAlsEntry& a, const RawAlsEntry& b) { return a.sort_key < b.sort_key; });
    auto last = std::unique(
        ws.raw_als.begin(),
        ws.raw_als.end(),
        [](const RawAlsEntry& a, const RawAlsEntry& b) { return a.sort_key == b.sort_key; });
    ws.raw_als.erase(last, ws.raw_als.end());

    ws.als_list.reserve(ws.raw_als.size());
    for (const auto& raw : ws.raw_als) {
        Als als{};
        als.size = static_cast<uint8_t>((raw.sort_key >> 32) & 0xFFu);
        als.cells[0] = static_cast<uint8_t>((raw.sort_key >> 24) & 0xFFu);
        als.cells[1] = static_cast<uint8_t>((raw.sort_key >> 16) & 0xFFu);
        als.cells[2] = static_cast<uint8_t>((raw.sort_key >> 8) & 0xFFu);
        als.cells[3] = static_cast<uint8_t>(raw.sort_key & 0xFFu);
        als.cand_mask = raw.cand_mask;

        CellMask cm = CellMask::empty();
        CellMask ap = CellMask::empty();
        for (uint8_t idx = 0; idx < als.size; ++idx) {
            const uint8_t c = als.cells[idx];
            cm.set(c);
            ap |= PEER_MASK[c];
        }
        als.cells_mask = cm;
        als.any_peer_mask = ap;

        for_each_digit(als.cand_mask, [&](uint8_t d) {
            const uint16_t bit = BIT[d];
            CellMask dc = CellMask::empty();
            CellMask dp = ALL_CELLS_MASK;
            for (uint8_t idx = 0; idx < als.size; ++idx) {
                const uint8_t c = als.cells[idx];
                if ((board.cands[c] & bit) != 0) {
                    dc.set(c);
                    dp &= PEER_MASK[c];
                }
            }
            als.digit_cells[d] = dc;
            als.digit_peers[d] = dp;
        });

        ws.als_list.push_back(als);
    }

    ws.has_als = true;
}

void ensure_rcc_adj(const Board& board, Tier4Workspace& ws) {
    if (ws.has_rcc_adj) return;
    ensure_als_list(board, ws);

    const std::size_t n = ws.als_list.size();
    ws.rcc_pairs.clear();
    ws.rcc_deg.assign(n, 0);

    for (std::size_t i = 0; i < n; ++i) {
        const Als& a = ws.als_list[i];
        for (std::size_t j = i + 1; j < n; ++j) {
            const Als& b = ws.als_list[j];
            if ((a.cells_mask & b.cells_mask).any()) continue;
            // Lossless pruning #1: skip immediately if no cell in B sees any cell in A
            if ((a.any_peer_mask & b.cells_mask).none()) continue;
            const uint16_t common = static_cast<uint16_t>(a.cand_mask & b.cand_mask);
            if (common == 0) continue;

            uint16_t rcc_mask = 0;
            for_each_digit(common, [&](uint8_t d) {
                if ((a.digit_cells[d] & b.digit_peers[d]) == a.digit_cells[d]) {
                    rcc_mask |= BIT[d];
                }
            });
            if (rcc_mask != 0) {
                ws.rcc_pairs.push_back(
                    RccPair{static_cast<uint16_t>(i), static_cast<uint16_t>(j), rcc_mask});
                ++ws.rcc_deg[i];
                ++ws.rcc_deg[j];
            }
        }
    }

    // 2-pass flat CSR build: because rcc_pairs is ordered by ascending (a, b),
    // every node's slice [rcc_offsets[k]..rcc_offsets[k+1]) is strictly ascending by nbr.
    ws.rcc_offsets.resize(n + 1);
    uint32_t acc = 0;
    for (std::size_t i = 0; i < n; ++i) {
        ws.rcc_offsets[i] = acc;
        acc += ws.rcc_deg[i];
    }
    ws.rcc_offsets[n] = acc;

    ws.rcc_cursor = ws.rcc_offsets;
    ws.rcc_edges.resize(acc);
    for (const auto& p : ws.rcc_pairs) {
        ws.rcc_edges[ws.rcc_cursor[p.a]++] = RccEdge{p.b, p.rcc_mask};
        ws.rcc_edges[ws.rcc_cursor[p.b]++] = RccEdge{p.a, p.rcc_mask};
    }

    ws.has_rcc_adj = true;
}

void build_grouped_digit_graph(
    const Board& board,
    uint8_t digit,
    CellMask cand_mask_d,
    GroupedDigitGraph& out) noexcept {
    const uint16_t bit = BIT[digit];
    int m = 0;

    // 1. Single-cell nodes (c,) in ascending 0..80 order
    cand_mask_d.for_each([&](uint8_t c) {
        assert(m < kMaxGroupedNodes);
        out.node_cells[m][0] = c;
        out.node_size[m] = 1;
        out.node_mask[m] = CELL_BIT[c];
        out.node_peers[m] = PEER_MASK[c];
        ++m;
    });

    // 2. Box-line 2- or 3-cell mini-groups in canonical (b in 0..8, BOX_ROWS[b] + BOX_COLS[b]) order
    for (int b = 0; b < 9; ++b) {
        std::array<uint8_t, 6> lines = {
            BOX_ROWS[b][0], BOX_ROWS[b][1], BOX_ROWS[b][2],
            BOX_COLS[b][0], BOX_COLS[b][1], BOX_COLS[b][2],
        };
        for (uint8_t u : lines) {
            const auto& inter = BOX_LINE_INTERSECTIONS[b][u];
            uint8_t g_cnt = 0;
            std::array<uint8_t, 3> g_cells{};
            CellMask gm = CellMask::empty();
            CellMask gp = ALL_CELLS_MASK;
            for (uint8_t c : inter) {
                if (board.values[c] == 0 && (board.cands[c] & bit) != 0) {
                    g_cells[g_cnt++] = c;
                    gm.set(c);
                    gp &= PEER_MASK[c];
                }
            }
            if (g_cnt >= 2) {
                assert(m < kMaxGroupedNodes);
                out.node_cells[m] = g_cells;
                out.node_size[m] = g_cnt;
                out.node_mask[m] = gm;
                out.node_peers[m] = gp;
                ++m;
            }
        }
    }

    // 3. Add 2-cell non-corner arm subsets for 5-cell cross Empty Rectangles
    // so box strong links ([r1c1/r2c1/r3c1] = [r1c2/r1c3] and transpose) are never missed.
    for (int b = 0; b < 9; ++b) {
        std::array<uint8_t, 9> box_pos{};
        int n_bp = 0;
        for (uint8_t c : BOXES[b]) {
            if (board.values[c] == 0 && (board.cands[c] & bit) != 0) {
                box_pos[n_bp++] = c;
            }
        }
        if (n_bp != 5) continue;
        bool found_er = false;
        for (uint8_t er_row : BOX_ROWS[b]) {
            for (uint8_t er_col_u : BOX_COLS[b]) {
                const uint8_t er_col = static_cast<uint8_t>(er_col_u - 9);
                const uint8_t corner = static_cast<uint8_t>(er_row * 9 + er_col);
                if (board.values[corner] != 0 || (board.cands[corner] & bit) == 0) continue;
                std::array<uint8_t, 2> row_arm{};
                int n_ra = 0;
                std::array<uint8_t, 2> col_arm{};
                int n_ca = 0;
                bool valid_er = true;
                for (int i = 0; i < n_bp; ++i) {
                    const uint8_t c = box_pos[i];
                    if (c == corner) continue;
                    if (ROW[c] == er_row) {
                        if (n_ra < 2) row_arm[n_ra] = c;
                        ++n_ra;
                    } else if (COL[c] == er_col) {
                        if (n_ca < 2) col_arm[n_ca] = c;
                        ++n_ca;
                    } else {
                        valid_er = false;
                        break;
                    }
                }
                if (valid_er && n_ra == 2 && n_ca == 2) {
                    const std::array<std::array<uint8_t, 2>, 2> arms = {row_arm, col_arm};
                    for (const auto& arm : arms) {
                        assert(m < kMaxGroupedNodes);
                        out.node_cells[m] = {arm[0], arm[1], 0};
                        out.node_size[m] = 2;
                        out.node_mask[m] = CELL_BIT[arm[0]] | CELL_BIT[arm[1]];
                        out.node_peers[m] = PEER_MASK[arm[0]] & PEER_MASK[arm[1]];
                        ++m;
                    }
                    found_er = true;
                    break;
                }
            }
            if (found_er) break;
        }
    }

    out.num_nodes = m;
    for (int i = 0; i < m; ++i) {
        out.strong_deg[i] = 0;
        out.weak_deg[i] = 0;
    }

    // Strong links: disjoint partition of a unit's digit candidates
    for (int u = 0; u < kUnits; ++u) {
        const CellMask u_mask = UNIT_CELL_MASKS[u] & cand_mask_d;
        if (u_mask.popcount() < 2) continue;

        SmallVec<uint8_t, 16> in_u{};
        for (int i = 0; i < m; ++i) {
            if ((out.node_mask[i] & u_mask) == out.node_mask[i]) {
                in_u.push_back(static_cast<uint8_t>(i));
            }
        }
        const std::size_t n_in = in_u.size();
        for (std::size_t a_idx = 0; a_idx < n_in; ++a_idx) {
            const uint8_t i = in_u[a_idx];
            const CellMask mi = out.node_mask[i];
            for (std::size_t b_idx = a_idx + 1; b_idx < n_in; ++b_idx) {
                const uint8_t j = in_u[b_idx];
                const CellMask mj = out.node_mask[j];
                if ((mi & mj).none() && (mi | mj) == u_mask) {
                    assert(out.strong_deg[i] < 8);
                    out.strong_adj[i][out.strong_deg[i]++] = j;
                    assert(out.strong_deg[j] < 8);
                    out.strong_adj[j][out.strong_deg[j]++] = i;
                }
            }
        }
    }

    // Explicitly deduplicate and sort strong_adj in ascending node-index order
    for (int i = 0; i < m; ++i) {
        uint8_t deg = out.strong_deg[i];
        if (deg > 1) {
            auto beg = out.strong_adj[i].begin();
            std::sort(beg, beg + deg);
            auto end_u = std::unique(beg, beg + deg);
            out.strong_deg[i] = static_cast<uint8_t>(end_u - beg);
        }
    }

    // Weak links: disjoint nodes where every cell of j sees every cell of i (naturally ascending)
    for (int i = 0; i < m; ++i) {
        const CellMask mi = out.node_mask[i];
        const CellMask pi = out.node_peers[i];
        for (int j = i + 1; j < m; ++j) {
            const CellMask mj = out.node_mask[j];
            if ((mi & mj).none() && (mj & pi) == mj) {
                assert(out.weak_deg[i] < kMaxGroupedNodes);
                out.weak_adj[i][out.weak_deg[i]++] = static_cast<uint8_t>(j);
                assert(out.weak_deg[j] < kMaxGroupedNodes);
                out.weak_adj[j][out.weak_deg[j]++] = static_cast<uint8_t>(i);
            }
        }
    }
}

bool find_chain_on_graph(
    const Board& board,
    Tier4Workspace& ws,
    ChainMode mode,
    uint8_t max_depth,
    Step& out,
    std::string* detail) {
    if (max_depth < 1) return false;

    const LinkGraph& g = ws.graph;
    const Tech tech = (mode == ChainMode::X_CHAIN)
                          ? Tech::X_CHAIN
                          : ((mode == ChainMode::XY_CHAIN) ? Tech::XY_CHAIN : Tech::AIC);

    // Build start_nodes in exact canonical order matching python/techniques/tier4.py:
    //   X_CHAIN  : digit-major (d = 1..9, c = 0..80)
    //   XY_CHAIN : cell-major over bivalue cells (c = 0..80, d0 = 0..8)
    //   AIC      : cell-major (0..728)
    SmallVec<uint16_t, kChainNodes> start_nodes{};
    if (mode == ChainMode::X_CHAIN) {
        for (uint8_t d0 = 0; d0 < 9; ++d0) {
            for (uint8_t c = 0; c < kCells; ++c) {
                const uint16_t s = static_cast<uint16_t>(c * 9 + d0);
                if (g.strong_unit_deg[s] > 0) start_nodes.push_back(s);
            }
        }
    } else if (mode == ChainMode::XY_CHAIN) {
        for (uint8_t c = 0; c < kCells; ++c) {
            if (g.is_bivalue_cell[c] == 0) continue;
            for (uint8_t d0 = 0; d0 < 9; ++d0) {
                const uint16_t s = static_cast<uint16_t>(c * 9 + d0);
                if (g.strong_cell_deg[s] > 0) start_nodes.push_back(s);
            }
        }
    } else {
        for (uint16_t s = 0; s < kChainNodes; ++s) {
            if (g.strong_all_deg[s] > 0) start_nodes.push_back(s);
        }
    }

    int best_depth = static_cast<int>(max_depth) + 1;
    bool has_best = false;
    bool best_is_self = false;
    bool best_is_closed = false;
    uint16_t best_s = 0;
    SmallVec<uint16_t, 32> best_path{};
    Step best_step{};

    ElimBuffer elim_buf{};
    SmallVec<uint16_t, 32> path_scratch{};
    NodeBitset revisit_seen{};

    auto for_each_strong_node = [&](uint16_t u, auto&& fn) noexcept {
        const uint16_t* nbrs = nullptr;
        uint8_t deg = 0;
        if (mode == ChainMode::X_CHAIN) {
            nbrs = g.strong_unit[u].data();
            deg = g.strong_unit_deg[u];
        } else if (mode == ChainMode::XY_CHAIN) {
            nbrs = g.strong_cell[u].data();
            deg = g.strong_cell_deg[u];
        } else {
            nbrs = g.strong_all[u].data();
            deg = g.strong_all_deg[u];
        }
        for (uint8_t k = 0; k < deg; ++k) fn(nbrs[k]);
    };

    auto for_each_weak_node = [&](uint16_t u, auto&& fn) noexcept {
        const uint16_t* nbrs = nullptr;
        uint8_t deg = 0;
        if (mode == ChainMode::X_CHAIN) {
            nbrs = g.weak_peer[u].data();
            deg = g.weak_peer_deg[u];
        } else if (mode == ChainMode::XY_CHAIN) {
            nbrs = g.weak_biv[u].data();
            deg = g.weak_biv_deg[u];
        } else {
            nbrs = g.weak_all[u].data();
            deg = g.weak_all_deg[u];
        }
        for (uint8_t k = 0; k < deg; ++k) fn(nbrs[k]);
    };

    auto eval_chain_ring = [&](const SmallVec<uint16_t, 32>& cand_path) noexcept -> bool {
        compute_continuous_loop_elims(board, g, mode, cand_path, elim_buf);
        return elim_buf.any();
    };

    for (std::size_t si = 0; si < start_nodes.size(); ++si) {
        const uint16_t s = start_nodes[si];
        const int limit = (best_depth > static_cast<int>(max_depth))
                              ? static_cast<int>(max_depth)
                              : (best_depth - 2);
        if (limit < 1) break;

        const uint32_t epoch = ws.next_epoch();
        ws.visited_off[s] = epoch;
        ws.dist_off[s] = 0;
        ws.frontier.clear();
        ws.frontier.push_back(s);

        int depth = 0;
        bool found_for_s = false;

        while (!ws.frontier.empty() && depth < limit) {
            // Odd depth: strong links OFF -> ON (frontier is strictly ascending)
            ++depth;
            ws.next_on.clear();
            ws.cnl_revisit.clear();
            if (depth >= 3) revisit_seen.clear();
            for (std::size_t fi = 0; fi < ws.frontier.size(); ++fi) {
                const uint16_t u = ws.frontier[fi];
                const uint16_t* nbrs = nullptr;
                uint8_t deg = 0;
                if (mode == ChainMode::X_CHAIN) {
                    nbrs = g.strong_unit[u].data();
                    deg = g.strong_unit_deg[u];
                } else if (mode == ChainMode::XY_CHAIN) {
                    nbrs = g.strong_cell[u].data();
                    deg = g.strong_cell_deg[u];
                } else {
                    nbrs = g.strong_all[u].data();
                    deg = g.strong_all_deg[u];
                }
                for (uint8_t k = 0; k < deg; ++k) {
                    const uint16_t v = nbrs[k];
                    if (ws.visited_on[v] != epoch) {
                        ws.visited_on[v] = epoch;
                        ws.dist_on[v] = static_cast<int8_t>(depth);
                        ws.parent_on[v] = static_cast<int16_t>(u);
                        ws.next_on.push_back(v);
                    } else if (
                        depth >= 3 &&
                        v > s &&
                        is_weak_link_geom(g, mode, s, v) &&
                        !revisit_seen.test(v)) {
                        revisit_seen.set(v);
                        ws.cnl_revisit.push_back(v);
                    }
                }
            }

            if (ws.next_on.empty() && ws.cnl_revisit.empty()) break;
            std::sort(ws.next_on.begin(), ws.next_on.end());

            const SmallVec<uint16_t, kChainNodes>* ep_ptr = &ws.next_on;
            if (!ws.cnl_revisit.empty()) {
                std::sort(ws.cnl_revisit.begin(), ws.cnl_revisit.end());
                merge_sorted_unique(ws.next_on, ws.cnl_revisit, ws.endpoints);
                ep_ptr = &ws.endpoints;
            }
            const auto& endpoints = *ep_ptr;

            // Check endpoints in canonical ascending order (t == s or t > s)
            for (std::size_t ti = 0; ti < endpoints.size(); ++ti) {
                const uint16_t t = endpoints[ti];
                if (t == s) {
                    const uint8_t cs = static_cast<uint8_t>(s / 9);
                    const uint8_t ds = static_cast<uint8_t>((s % 9) + 1);
                    best_depth = depth;
                    has_best = true;
                    best_is_self = true;
                    best_is_closed = false;
                    best_s = s;
                    best_step.reset(tech, 4);
                    best_step.placements.push_back(CellDigit{cs, ds});
                    if (detail != nullptr) {
                        reconstruct_path(t, ws.parent_on, ws.parent_off, depth, best_path);
                    }
                    found_for_s = true;
                    break;
                }
                if (t > s) {
                    const bool is_revisit = (ws.dist_on[t] != depth);
                    // Ring-aware Continuous Nice Loop upgrade (with simple-ring DAG fallback)
                    if (depth >= 3 && is_weak_link_geom(g, mode, s, t)) {
                        bool ring_found = false;
                        bool fast_simple_zero = false;
                        if (!is_revisit) {
                            reconstruct_path(t, ws.parent_on, ws.parent_off, depth, path_scratch);
                            if (is_simple_path(path_scratch)) {
                                compute_continuous_loop_elims(board, g, mode, path_scratch, elim_buf);
                                if (elim_buf.any()) {
                                    ring_found = true;
                                } else {
                                    fast_simple_zero = true;
                                }
                            }
                        }
                        if (!ring_found) {
                            ring_found = find_simple_ring_path(
                                s,
                                t,
                                depth,
                                epoch,
                                ws,
                                for_each_strong_node,
                                for_each_weak_node,
                                eval_chain_ring,
                                path_scratch);
                        }
                        if (ring_found) {
                            best_depth = depth;
                            has_best = true;
                            best_is_self = false;
                            best_is_closed = true;
                            best_s = s;
                            best_step.reset(tech, 4);
                            elim_buf.flush(best_step);
                            if (detail != nullptr) {
                                best_path = path_scratch;
                            }
                            found_for_s = true;
                            break;
                        }
                        if (is_revisit || fast_simple_zero) {
                            continue;
                        }
                    }

                    // Standard open-chain eliminations
                    elim_buf.clear();
                    add_pair_eliminations(board, g, mode, s, t, elim_buf);
                    if (elim_buf.any()) {
                        best_depth = depth;
                        has_best = true;
                        best_is_self = false;
                        best_is_closed = false;
                        best_s = s;
                        best_step.reset(tech, 4);
                        elim_buf.flush(best_step);
                        if (detail != nullptr) {
                            reconstruct_path(t, ws.parent_on, ws.parent_off, depth, best_path);
                        }
                        found_for_s = true;
                        break;
                    }
                }
            }

            if (found_for_s || ws.next_on.empty() || depth + 1 >= limit) break;

            // Even depth: weak links ON -> OFF (next_on is strictly ascending)
            ++depth;
            ws.next_off.clear();
            for (std::size_t vi = 0; vi < ws.next_on.size(); ++vi) {
                const uint16_t v = ws.next_on[vi];
                const uint16_t* nbrs = nullptr;
                uint8_t deg = 0;
                if (mode == ChainMode::X_CHAIN) {
                    nbrs = g.weak_peer[v].data();
                    deg = g.weak_peer_deg[v];
                } else if (mode == ChainMode::XY_CHAIN) {
                    nbrs = g.weak_biv[v].data();
                    deg = g.weak_biv_deg[v];
                } else {
                    nbrs = g.weak_all[v].data();
                    deg = g.weak_all_deg[v];
                }
                for (uint8_t k = 0; k < deg; ++k) {
                    const uint16_t u = nbrs[k];
                    if (ws.visited_off[u] != epoch) {
                        ws.visited_off[u] = epoch;
                        ws.dist_off[u] = static_cast<int8_t>(depth);
                        ws.parent_off[u] = static_cast<int16_t>(v);
                        ws.next_off.push_back(u);
                    }
                }
            }
            std::sort(ws.next_off.begin(), ws.next_off.end());
            ws.frontier = ws.next_off;
        }
    }

    if (!has_best) return false;
    out = best_step;
    if (detail != nullptr) {
        if (best_is_self) {
            const uint8_t cs = static_cast<uint8_t>(best_s / 9);
            const uint8_t ds = static_cast<uint8_t>((best_s % 9) + 1);
            *detail = "self-confirm " + cell_name(cs) + "=" + std::to_string(ds) +
                      " [len=" + std::to_string(best_depth) + "]: " +
                      format_chain_path(best_path, false);
        } else if (best_is_closed) {
            *detail = "Continuous Loop [len=" + std::to_string(best_depth + 1) + "] " +
                      format_chain_path(best_path, true) + " => " + format_elims(out);
        } else {
            *detail = "[len=" + std::to_string(best_depth) + "] " +
                      format_chain_path(best_path, false) + " => " + format_elims(out);
        }
    }
    return true;
}

bool find_x_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail) {
    ensure_link_graph(board, ws);
    return find_chain_on_graph(board, ws, ChainMode::X_CHAIN, max_depth, out, detail);
}

bool find_xy_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail) {
    ensure_link_graph(board, ws);
    return find_chain_on_graph(board, ws, ChainMode::XY_CHAIN, max_depth, out, detail);
}

bool find_aic(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail) {
    ensure_link_graph(board, ws);
    return find_chain_on_graph(board, ws, ChainMode::AIC, max_depth, out, detail);
}

bool find_grouped_x_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail) {
    if (max_depth < 1) return false;
    ensure_link_graph(board, ws);

    int best_depth = static_cast<int>(max_depth) + 1;
    bool has_best = false;
    Step best_step{};
    std::string best_detail;

    SmallVec<uint16_t, 32> path_scratch{};
    NodeBitset revisit_seen{};
    GroupedDigitGraph& g = ws.grouped;

    auto for_each_grouped_strong = [&](uint16_t u, auto&& fn) noexcept {
        const uint8_t deg = g.strong_deg[u];
        for (uint8_t k = 0; k < deg; ++k) fn(static_cast<uint16_t>(g.strong_adj[u][k]));
    };

    auto for_each_grouped_weak = [&](uint16_t u, auto&& fn) noexcept {
        const uint8_t deg = g.weak_deg[u];
        for (uint8_t k = 0; k < deg; ++k) fn(static_cast<uint16_t>(g.weak_adj[u][k]));
    };

    for (uint8_t d = 1; d <= 9; ++d) {
        // Zero-side-effect speedup: no strictly shorter odd chain than depth 1 is possible
        if (best_depth == 1) break;
        const CellMask cand_mask_d = ws.graph.cand_cells_mask[d];
        if (cand_mask_d.popcount() < 2) continue;

        build_grouped_digit_graph(board, d, cand_mask_d, g);
        const int m = g.num_nodes;
        CellMask ring_target = CellMask::empty();

        auto eval_grouped_ring = [&](const SmallVec<uint16_t, 32>& cand_path) noexcept -> bool {
            CellMask target = CellMask::empty();
            const std::size_t np = cand_path.size();
            for (std::size_t idx = 1; idx < np; idx += 2) {
                const uint8_t a = static_cast<uint8_t>(cand_path[idx]);
                const uint8_t b = static_cast<uint8_t>(cand_path[(idx + 1) % np]);
                target |= g.node_peers[a] & g.node_peers[b] &
                          ~(g.node_mask[a] | g.node_mask[b]) & cand_mask_d;
            }
            ring_target = target;
            return target.any();
        };

        for (int s = 0; s < m; ++s) {
            if (g.strong_deg[s] == 0) continue;
            const int limit = (best_depth > static_cast<int>(max_depth))
                                  ? static_cast<int>(max_depth)
                                  : (best_depth - 2);
            if (limit < 1) break;

            const uint32_t epoch = ws.next_epoch();
            ws.visited_off[static_cast<std::size_t>(s)] = epoch;
            ws.dist_off[static_cast<std::size_t>(s)] = 0;
            ws.frontier.clear();
            ws.frontier.push_back(static_cast<uint16_t>(s));

            const CellMask ms = g.node_mask[s];
            const CellMask ps = g.node_peers[s];

            int depth = 0;
            bool found_for_s = false;

            while (!ws.frontier.empty() && depth < limit) {
                // Odd depth: strong links OFF -> ON
                ++depth;
                ws.next_on.clear();
                ws.cnl_revisit.clear();
                if (depth >= 3) revisit_seen.clear();
                for (std::size_t fi = 0; fi < ws.frontier.size(); ++fi) {
                    const uint8_t u = static_cast<uint8_t>(ws.frontier[fi]);
                    const uint8_t deg = g.strong_deg[u];
                    for (uint8_t k = 0; k < deg; ++k) {
                        const uint8_t v = g.strong_adj[u][k];
                        if (ws.visited_on[v] != epoch) {
                            ws.visited_on[v] = epoch;
                            ws.dist_on[v] = static_cast<int8_t>(depth);
                            ws.parent_on[v] = static_cast<int16_t>(u);
                            ws.next_on.push_back(v);
                        } else if (depth >= 3 && static_cast<int>(v) > s && !revisit_seen.test(v)) {
                            const CellMask mv = g.node_mask[v];
                            if ((ms & mv).none() && ((mv & ps) == mv)) {
                                revisit_seen.set(v);
                                ws.cnl_revisit.push_back(v);
                            }
                        }
                    }
                }

                if (ws.next_on.empty() && ws.cnl_revisit.empty()) break;
                std::sort(ws.next_on.begin(), ws.next_on.end());

                const SmallVec<uint16_t, kChainNodes>* ep_ptr = &ws.next_on;
                if (!ws.cnl_revisit.empty()) {
                    std::sort(ws.cnl_revisit.begin(), ws.cnl_revisit.end());
                    merge_sorted_unique(ws.next_on, ws.cnl_revisit, ws.endpoints);
                    ep_ptr = &ws.endpoints;
                }
                const auto& endpoints = *ep_ptr;

                for (std::size_t ti = 0; ti < endpoints.size(); ++ti) {
                    const int t = static_cast<int>(endpoints[ti]);
                    if (t < s) continue;

                    const bool is_revisit = (ws.dist_on[static_cast<std::size_t>(t)] != depth);
                    // Ring-aware Continuous Nice Loop upgrade (with simple-ring DAG fallback)
                    if (t > s && depth >= 3) {
                        const CellMask mt = g.node_mask[t];
                        const bool is_weak = (ms & mt).none() && ((mt & ps) == mt);
                        if (is_weak) {
                            bool ring_found = false;
                            bool fast_simple_zero = false;
                            if (!is_revisit) {
                                reconstruct_path(
                                    static_cast<uint16_t>(t), ws.parent_on, ws.parent_off, depth, path_scratch);
                                if (is_simple_path(path_scratch)) {
                                    if (eval_grouped_ring(path_scratch)) {
                                        ring_found = true;
                                    } else {
                                        fast_simple_zero = true;
                                    }
                                }
                            }
                            if (!ring_found) {
                                ring_found = find_simple_ring_path(
                                    static_cast<uint16_t>(s),
                                    static_cast<uint16_t>(t),
                                    depth,
                                    epoch,
                                    ws,
                                    for_each_grouped_strong,
                                    for_each_grouped_weak,
                                    eval_grouped_ring,
                                    path_scratch);
                            }
                            if (ring_found) {
                                best_depth = depth;
                                has_best = true;
                                best_step.reset(Tech::X_CHAIN, 4);
                                ring_target.for_each([&](uint8_t c) {
                                    best_step.eliminations.push_back(CellDigit{c, d});
                                });
                                if (detail != nullptr) {
                                    best_detail =
                                        "Grouped X-Chain Continuous Loop d=" + std::to_string(d) +
                                        " [len=" + std::to_string(depth + 1) + "] " +
                                        format_grouped_chain_path(g, path_scratch, true) +
                                        " => " + format_elims(best_step);
                                }
                                found_for_s = true;
                                break;
                            }
                            if (is_revisit || fast_simple_zero) {
                                continue;
                            }
                        }
                    }

                    // Endpoint step: t == s (self-confirm) or t > s (open chain)
                    if (t == s) {
                        if (g.node_size[s] == 1) {
                            const uint8_t cs = g.node_cells[s][0];
                            best_depth = depth;
                            has_best = true;
                            best_step.reset(Tech::X_CHAIN, 4);
                            best_step.placements.push_back(CellDigit{cs, d});
                            if (detail != nullptr) {
                                reconstruct_path(
                                    static_cast<uint16_t>(t), ws.parent_on, ws.parent_off, depth, path_scratch);
                                best_detail =
                                    "Grouped X-Chain d=" + std::to_string(d) + " self-confirm " +
                                    cell_name(cs) + "=" + std::to_string(d) +
                                    " [len=" + std::to_string(depth) + "]: " +
                                    format_grouped_chain_path(g, path_scratch, false);
                            }
                            found_for_s = true;
                            break;
                        }
                        const CellMask target = g.node_peers[s] & ~g.node_mask[s] & cand_mask_d;
                        if (target.any()) {
                            best_depth = depth;
                            has_best = true;
                            best_step.reset(Tech::X_CHAIN, 4);
                            target.for_each([&](uint8_t c) {
                                best_step.eliminations.push_back(CellDigit{c, d});
                            });
                            if (detail != nullptr) {
                                reconstruct_path(
                                    static_cast<uint16_t>(t), ws.parent_on, ws.parent_off, depth, path_scratch);
                                best_detail =
                                    "Grouped X-Chain d=" + std::to_string(d) + " self-confirm " +
                                    format_group_node(g, static_cast<uint8_t>(s)) +
                                    " [len=" + std::to_string(depth) + "]: " +
                                    format_grouped_chain_path(g, path_scratch, false) +
                                    " => " + format_elims(best_step);
                            }
                            found_for_s = true;
                            break;
                        }
                    } else {  // t > s
                        const CellMask target =
                            g.node_peers[s] & g.node_peers[t] &
                            ~(g.node_mask[s] | g.node_mask[t]) & cand_mask_d;
                        if (target.any()) {
                            best_depth = depth;
                            has_best = true;
                            best_step.reset(Tech::X_CHAIN, 4);
                            target.for_each([&](uint8_t c) {
                                best_step.eliminations.push_back(CellDigit{c, d});
                            });
                            if (detail != nullptr) {
                                reconstruct_path(
                                    static_cast<uint16_t>(t), ws.parent_on, ws.parent_off, depth, path_scratch);
                                best_detail =
                                    "Grouped X-Chain d=" + std::to_string(d) +
                                    " [len=" + std::to_string(depth) + "] " +
                                    format_grouped_chain_path(g, path_scratch, false) +
                                    " => " + format_elims(best_step);
                            }
                            found_for_s = true;
                            break;
                        }
                    }
                }

                if (found_for_s || ws.next_on.empty() || depth + 1 >= limit) break;

                // Even depth: weak links ON -> OFF
                ++depth;
                ws.next_off.clear();
                for (std::size_t vi = 0; vi < ws.next_on.size(); ++vi) {
                    const uint8_t v = static_cast<uint8_t>(ws.next_on[vi]);
                    const uint8_t deg = g.weak_deg[v];
                    for (uint8_t k = 0; k < deg; ++k) {
                        const uint8_t u = g.weak_adj[v][k];
                        if (ws.visited_off[u] != epoch) {
                            ws.visited_off[u] = epoch;
                            ws.dist_off[u] = static_cast<int8_t>(depth);
                            ws.parent_off[u] = static_cast<int16_t>(v);
                            ws.next_off.push_back(u);
                        }
                    }
                }
                std::sort(ws.next_off.begin(), ws.next_off.end());
                ws.frontier = ws.next_off;
            }
        }
    }

    if (!has_best) return false;
    out = best_step;
    if (detail != nullptr) *detail = std::move(best_detail);
    return true;
}

bool find_als_xz(
    const Board& board,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail) {
    ensure_link_graph(board, ws);
    ensure_als_list(board, ws);

    const std::size_t n_als = ws.als_list.size();
    if (n_als < 2) return false;

    const auto& cand_cells_mask = ws.graph.cand_cells_mask;
    ElimBuffer elim_buf{};

    for (std::size_t i = 0; i < n_als; ++i) {
        const Als& a = ws.als_list[i];
        for (std::size_t j = i + 1; j < n_als; ++j) {
            const Als& b = ws.als_list[j];
            if ((a.cells_mask & b.cells_mask).any()) continue;
            if ((a.cells_mask & b.any_peer_mask).none()) continue;

            const uint16_t common = static_cast<uint16_t>(a.cand_mask & b.cand_mask);
            if (popcount9(common) < 2) continue;

            SmallVec<uint8_t, 3> rccs{};
            unsigned cm_bits = common;
            while (cm_bits != 0) {
                const uint8_t d = static_cast<uint8_t>(std::countr_zero(cm_bits) + 1);
                cm_bits &= (cm_bits - 1);
                if ((a.digit_cells[d] & b.digit_peers[d]) == a.digit_cells[d]) {
                    rccs.push_back(d);
                    if (rccs.size() > 2) break;
                }
            }

            if (rccs.size() == 1) {
                const uint8_t x = rccs[0];
                const CellMask union_cells = a.cells_mask | b.cells_mask;
                elim_buf.clear();
                for_each_digit(static_cast<uint16_t>(common ^ BIT[x]), [&](uint8_t z) {
                    const CellMask target =
                        a.digit_peers[z] & b.digit_peers[z] & ~union_cells & cand_cells_mask[z];
                    if (target.any()) elim_buf.add_cells_digit(target, z);
                });
                if (elim_buf.any()) {
                    out.reset(Tech::ALS_XZ, 4);
                    elim_buf.flush(out);
                    if (detail != nullptr) {
                        *detail = "Singly-linked RCC=" + std::to_string(x) +
                                  " A=[" + format_cells_csv(a.cells.data(), a.size) +
                                  "] B=[" + format_cells_csv(b.cells.data(), b.size) +
                                  "] => " + format_elims(out);
                    }
                    return true;
                }
            } else if (rccs.size() == 2) {
                const uint8_t x1 = rccs[0];
                const uint8_t x2 = rccs[1];
                const uint16_t rcc_mask = static_cast<uint16_t>(BIT[x1] | BIT[x2]);
                const CellMask union_cells = a.cells_mask | b.cells_mask;
                elim_buf.clear();

                // Eliminate both RCCs from common peers outside A U B
                for (uint8_t x : {x1, x2}) {
                    const CellMask target =
                        a.digit_peers[x] & b.digit_peers[x] & ~union_cells & cand_cells_mask[x];
                    if (target.any()) elim_buf.add_cells_digit(target, x);
                }

                // Non-RCC digits in A eliminate from peers outside A (including inside B)
                for_each_digit(static_cast<uint16_t>(a.cand_mask & ~rcc_mask), [&](uint8_t d) {
                    const CellMask target =
                        a.digit_peers[d] & ~a.cells_mask & cand_cells_mask[d];
                    if (target.any()) elim_buf.add_cells_digit(target, d);
                });

                // Non-RCC digits in B eliminate from peers outside B (including inside A)
                for_each_digit(static_cast<uint16_t>(b.cand_mask & ~rcc_mask), [&](uint8_t d) {
                    const CellMask target =
                        b.digit_peers[d] & ~b.cells_mask & cand_cells_mask[d];
                    if (target.any()) elim_buf.add_cells_digit(target, d);
                });

                if (elim_buf.any()) {
                    out.reset(Tech::ALS_XZ, 4);
                    elim_buf.flush(out);
                    if (detail != nullptr) {
                        *detail = "Doubly-linked RCC={" + std::to_string(x1) + "," +
                                  std::to_string(x2) + "} A=[" +
                                  format_cells_csv(a.cells.data(), a.size) + "] B=[" +
                                  format_cells_csv(b.cells.data(), b.size) + "] => " +
                                  format_elims(out);
                    }
                    return true;
                }
            }
        }
    }

    return false;
}

bool find_sue_de_coq(const Board& board, Step& out, std::string* detail) {
    struct SdcSubset {
        uint8_t size = 0;
        std::array<uint8_t, 3> cells{};
        CellMask mask{};
        uint16_t cand_mask = 0;
    };

    auto collect_sector_subsets =
        [&](const SmallVec<uint8_t, 6>& rest, uint16_t c_i, SmallVec<SdcSubset, 42>& dst) {
            dst.clear();
            const int nr = static_cast<int>(rest.size());
            const uint16_t not_ci = static_cast<uint16_t>(~c_i & kAllCands);

            // Size 1
            for (int i0 = 0; i0 < nr; ++i0) {
                const uint8_t c0 = rest[static_cast<std::size_t>(i0)];
                const uint16_t cm = board.cands[c0];
                if ((cm & c_i) != 0 && popcount9(cm) >= 2 && popcount9(static_cast<uint16_t>(cm & not_ci)) <= 0) {
                    dst.push_back(SdcSubset{1, {c0, 0, 0}, CELL_BIT[c0], cm});
                }
            }
            // Size 2
            if (nr >= 2) {
                for (int i0 = 0; i0 < nr; ++i0) {
                    const uint8_t c0 = rest[static_cast<std::size_t>(i0)];
                    for (int i1 = i0 + 1; i1 < nr; ++i1) {
                        const uint8_t c1 = rest[static_cast<std::size_t>(i1)];
                        const uint16_t cm = static_cast<uint16_t>(board.cands[c0] | board.cands[c1]);
                        if ((cm & c_i) != 0 && popcount9(cm) >= 3 &&
                            popcount9(static_cast<uint16_t>(cm & not_ci)) <= 1) {
                            dst.push_back(SdcSubset{2, {c0, c1, 0}, CELL_BIT[c0] | CELL_BIT[c1], cm});
                        }
                    }
                }
            }
            // Size 3
            if (nr >= 3) {
                for (int i0 = 0; i0 < nr; ++i0) {
                    const uint8_t c0 = rest[static_cast<std::size_t>(i0)];
                    for (int i1 = i0 + 1; i1 < nr; ++i1) {
                        const uint8_t c1 = rest[static_cast<std::size_t>(i1)];
                        const uint16_t m01 = static_cast<uint16_t>(board.cands[c0] | board.cands[c1]);
                        for (int i2 = i1 + 1; i2 < nr; ++i2) {
                            const uint8_t c2 = rest[static_cast<std::size_t>(i2)];
                            const uint16_t cm = static_cast<uint16_t>(m01 | board.cands[c2]);
                            if ((cm & c_i) != 0 && popcount9(cm) >= 4 &&
                                popcount9(static_cast<uint16_t>(cm & not_ci)) <= 2) {
                                dst.push_back(SdcSubset{
                                    3,
                                    {c0, c1, c2},
                                    CELL_BIT[c0] | CELL_BIT[c1] | CELL_BIT[c2],
                                    cm,
                                });
                            }
                        }
                    }
                }
            }
        };

    SmallVec<SdcSubset, 42> l_list{};
    SmallVec<SdcSubset, 42> b_list{};
    ElimBuffer elim_buf{};

    for (int b = 0; b < 9; ++b) {
        const auto& box_cells = BOXES[b];
        std::array<uint8_t, 6> lines = {
            BOX_ROWS[b][0], BOX_ROWS[b][1], BOX_ROWS[b][2],
            BOX_COLS[b][0], BOX_COLS[b][1], BOX_COLS[b][2],
        };
        for (uint8_t u : lines) {
            const auto& inter = BOX_LINE_INTERSECTIONS[b][u];
            CellMask inter_mask = CellMask::empty();
            SmallVec<uint8_t, 3> inter_empty{};
            for (uint8_t c : inter) {
                inter_mask.set(c);
                if (board.values[c] == 0) inter_empty.push_back(c);
            }
            if (inter_empty.size() < 2) continue;

            const auto& line_cells = UNITS[u];
            SmallVec<uint8_t, 6> line_rest{};
            for (uint8_t c : line_cells) {
                if (!inter_mask.test(c) && board.values[c] == 0) line_rest.push_back(c);
            }
            if (line_rest.empty()) continue;

            SmallVec<uint8_t, 6> box_rest{};
            for (uint8_t c : box_cells) {
                if (!inter_mask.test(c) && board.values[c] == 0) box_rest.push_back(c);
            }
            if (box_rest.empty()) continue;

            // Enumerate intersection subsets of size si in (2, 3) in lexicographic order
            SmallVec<SdcSubset, 4> inter_subs{};
            const int ni = static_cast<int>(inter_empty.size());
            // si == 2
            for (int i0 = 0; i0 < ni; ++i0) {
                for (int i1 = i0 + 1; i1 < ni; ++i1) {
                    const uint8_t c0 = inter_empty[static_cast<std::size_t>(i0)];
                    const uint8_t c1 = inter_empty[static_cast<std::size_t>(i1)];
                    const uint16_t ci = static_cast<uint16_t>(board.cands[c0] | board.cands[c1]);
                    if (popcount9(ci) >= 4) {
                        inter_subs.push_back(SdcSubset{2, {c0, c1, 0}, CELL_BIT[c0] | CELL_BIT[c1], ci});
                    }
                }
            }
            // si == 3
            if (ni == 3) {
                const uint8_t c0 = inter_empty[0];
                const uint8_t c1 = inter_empty[1];
                const uint8_t c2 = inter_empty[2];
                const uint16_t ci = static_cast<uint16_t>(board.cands[c0] | board.cands[c1] | board.cands[c2]);
                if (popcount9(ci) >= 5) {
                    inter_subs.push_back(SdcSubset{
                        3, {c0, c1, c2}, CELL_BIT[c0] | CELL_BIT[c1] | CELL_BIT[c2], ci});
                }
            }

            for (std::size_t is_idx = 0; is_idx < inter_subs.size(); ++is_idx) {
                const SdcSubset& isub = inter_subs[is_idx];
                const uint16_t c_i = isub.cand_mask;

                collect_sector_subsets(line_rest, c_i, l_list);
                if (l_list.empty()) continue;

                collect_sector_subsets(box_rest, c_i, b_list);
                if (b_list.empty()) continue;

                for (std::size_t li = 0; li < l_list.size(); ++li) {
                    const SdcSubset& lsub = l_list[li];
                    const uint16_t c_l = lsub.cand_mask;
                    for (std::size_t bi = 0; bi < b_list.size(); ++bi) {
                        const SdcSubset& bsub = b_list[bi];
                        const uint16_t c_b = bsub.cand_mask;
                        if ((c_l & c_b) != 0) continue;
                        if (popcount9(static_cast<uint16_t>(c_i | c_l | c_b)) !=
                            static_cast<int>(isub.size + lsub.size + bsub.size)) {
                            continue;
                        }

                        const CellMask l_excl = isub.mask | lsub.mask;
                        const CellMask b_excl = isub.mask | bsub.mask;
                        const uint16_t orphan = static_cast<uint16_t>(c_i & ~(c_l | c_b));
                        elim_buf.clear();

                        for (uint8_t c : line_cells) {
                            if (board.values[c] != 0) continue;
                            if (!l_excl.test(c)) {
                                elim_buf.add_mask(c, static_cast<uint16_t>(board.cands[c] & c_l));
                            }
                            if (orphan != 0 && !isub.mask.test(c)) {
                                elim_buf.add_mask(c, static_cast<uint16_t>(board.cands[c] & orphan));
                            }
                        }
                        for (uint8_t c : box_cells) {
                            if (board.values[c] != 0) continue;
                            if (!b_excl.test(c)) {
                                elim_buf.add_mask(c, static_cast<uint16_t>(board.cands[c] & c_b));
                            }
                            if (orphan != 0 && !isub.mask.test(c)) {
                                elim_buf.add_mask(c, static_cast<uint16_t>(board.cands[c] & orphan));
                            }
                        }

                        if (elim_buf.any()) {
                            out.reset(Tech::SUE_DE_COQ, 4);
                            elim_buf.flush(out);
                            if (detail != nullptr) {
                                *detail = "Sue de Coq b" + std::to_string(b + 1) + "/" +
                                          unit_name(u) + " I=[" +
                                          format_cells_csv(isub.cells.data(), isub.size) +
                                          "] L=[" + format_cells_csv(lsub.cells.data(), lsub.size) +
                                          "] B=[" + format_cells_csv(bsub.cells.data(), bsub.size) +
                                          "] => " + format_elims(out);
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

bool find_als_xy_wing(
    const Board& board,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail) {
    ensure_link_graph(board, ws);
    ensure_als_list(board, ws);

    const std::size_t n_als = ws.als_list.size();
    if (n_als < 3) return false;

    ensure_rcc_adj(board, ws);

    const auto& cand_cells_mask = ws.graph.cand_cells_mask;
    ElimBuffer elim_buf{};

    for (std::size_t k = 0; k < n_als; ++k) {
        const uint32_t beg = ws.rcc_offsets[k];
        const uint32_t end = ws.rcc_offsets[k + 1];
        if (end - beg < 2) continue;

        for (uint32_t p1 = beg; p1 < end; ++p1) {
            const uint16_t i = ws.rcc_edges[p1].nbr;
            const uint16_t rcc_ac = ws.rcc_edges[p1].rcc_mask;
            const Als& a = ws.als_list[i];

            for (uint32_t p2 = p1 + 1; p2 < end; ++p2) {
                const uint16_t j = ws.rcc_edges[p2].nbr;
                const uint16_t rcc_bc = ws.rcc_edges[p2].rcc_mask;
                const Als& b = ws.als_list[j];

                if ((a.cells_mask & b.cells_mask).any()) continue;
                // Lossless pruning #2: skip if no cell on the board can see both A and B
                if ((a.any_peer_mask & b.any_peer_mask).none()) continue;
                if (popcount9(rcc_ac) == 1 && rcc_ac == rcc_bc) continue;

                const uint16_t common_ab = static_cast<uint16_t>(a.cand_mask & b.cand_mask);
                if (common_ab == 0) continue;

                const CellMask union_ab = a.cells_mask | b.cells_mask;
                elim_buf.clear();
                uint16_t z_hits_mask = 0;

                for_each_digit(common_ab, [&](uint8_t z) {
                    const uint16_t z_bit = BIT[z];
                    const uint16_t rx = static_cast<uint16_t>(rcc_ac & ~z_bit);
                    const uint16_t ry = static_cast<uint16_t>(rcc_bc & ~z_bit);
                    if (rx == 0 || ry == 0 || (popcount9(rx) == 1 && rx == ry)) return;
                    const CellMask target =
                        a.digit_peers[z] & b.digit_peers[z] & ~union_ab & cand_cells_mask[z];
                    if (target.any()) {
                        z_hits_mask |= z_bit;
                        elim_buf.add_cells_digit(target, z);
                    }
                });

                if (elim_buf.any()) {
                    out.reset(Tech::ALS_XY_WING, 4);
                    elim_buf.flush(out);
                    if (detail != nullptr) {
                        const Als& c_als = ws.als_list[k];
                        std::string z_str;
                        for_each_digit(z_hits_mask, [&](uint8_t z) {
                            if (!z_str.empty()) z_str += ',';
                            z_str += std::to_string(z);
                        });
                        *detail = "ALS-XY-Wing z={" + z_str + "} C=[" +
                                  format_cells_csv(c_als.cells.data(), c_als.size) +
                                  "] A=[" + format_cells_csv(a.cells.data(), a.size) +
                                  "] B=[" + format_cells_csv(b.cells.data(), b.size) +
                                  "] => " + format_elims(out);
                    }
                    return true;
                }
            }
        }
    }

    return false;
}

bool find_tier4(
    const Board& board,
    const ScorerConfig& config,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail) {
    ws.reset_for_step();
    const uint8_t max_depth = config.max_aic_depth;

    if (find_x_chain(board, ws, max_depth, out, detail)) return true;
    if (find_grouped_x_chain(board, ws, max_depth, out, detail)) return true;
    if (find_xy_chain(board, ws, max_depth, out, detail)) return true;
    if (find_aic(board, ws, max_depth, out, detail)) return true;
    if (find_als_xz(board, ws, out, detail)) return true;
    if (find_sue_de_coq(board, out, detail)) return true;
    if (find_als_xy_wing(board, ws, out, detail)) return true;
    return false;
}

}  // namespace sudoku

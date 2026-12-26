#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <vector>

#include "core/board.hpp"
#include "core/cell_mask.hpp"
#include "core/tables.hpp"
#include "scorer/types.hpp"

namespace sudoku {

inline constexpr int kChainNodes = kCells * 9;  // 729 (cell, digit) candidate nodes
inline constexpr int kMaxGroupedNodes = 135;    // <= 81 single cells + 54 box-line mini-groups

enum class ChainMode : uint8_t {
    X_CHAIN = 0,
    XY_CHAIN = 1,
    AIC = 2,
};

/// Flat fixed-capacity bipartite candidate implication graph over 729 (cell, digit) nodes.
/// Zero dynamic allocations; lives inside per-thread Tier4Workspace.
struct LinkGraph {
    std::array<CellMask, 10> cand_cells_mask{};
    std::array<uint8_t, kCells> is_bivalue_cell{};

    std::array<std::array<uint16_t, 1>, kChainNodes> strong_cell{};
    std::array<uint8_t, kChainNodes> strong_cell_deg{};

    std::array<std::array<uint16_t, 4>, kChainNodes> strong_unit{};
    std::array<uint8_t, kChainNodes> strong_unit_deg{};

    std::array<std::array<uint16_t, 4>, kChainNodes> strong_all{};
    std::array<uint8_t, kChainNodes> strong_all_deg{};

    std::array<std::array<uint16_t, 20>, kChainNodes> weak_peer{};
    std::array<uint8_t, kChainNodes> weak_peer_deg{};

    std::array<std::array<uint16_t, 20>, kChainNodes> weak_biv{};
    std::array<uint8_t, kChainNodes> weak_biv_deg{};

    std::array<std::array<uint16_t, 28>, kChainNodes> weak_all{};
    std::array<uint8_t, kChainNodes> weak_all_deg{};
};

/// Flat single-digit grouped graph (single-cell + box-line mini-group nodes, M <= 135).
struct GroupedDigitGraph {
    int num_nodes = 0;
    std::array<std::array<uint8_t, 3>, kMaxGroupedNodes> node_cells{};
    std::array<uint8_t, kMaxGroupedNodes> node_size{};
    std::array<CellMask, kMaxGroupedNodes> node_mask{};
    std::array<CellMask, kMaxGroupedNodes> node_peers{};

    std::array<std::array<uint8_t, 8>, kMaxGroupedNodes> strong_adj{};
    std::array<uint8_t, kMaxGroupedNodes> strong_deg{};

    std::array<std::array<uint8_t, kMaxGroupedNodes>, kMaxGroupedNodes> weak_adj{};
    std::array<uint8_t, kMaxGroupedNodes> weak_deg{};
};

/// Almost Locked Set of size k in 1..4 within a single unit (k + 1 candidates).
struct Als {
    uint8_t size = 0;
    std::array<uint8_t, 4> cells{};
    CellMask cells_mask{};
    uint16_t cand_mask = 0;
    CellMask any_peer_mask{};
    std::array<CellMask, 10> digit_cells{};
    std::array<CellMask, 10> digit_peers{};
};

struct RawAlsEntry {
    uint64_t sort_key = 0;
    uint16_t cand_mask = 0;
};

struct RccPair {
    uint16_t a = 0;
    uint16_t b = 0;
    uint16_t rcc_mask = 0;
};

struct RccEdge {
    uint16_t nbr = 0;
    uint16_t rcc_mask = 0;
};

/// Reusable per-thread Tier 4 workspace (~160 KB flat buffers + pre-reserved vectors).
/// Allocate once per worker thread via std::unique_ptr<Tier4Workspace> (stack-safe on Windows).
struct Tier4Workspace {
    LinkGraph graph{};
    GroupedDigitGraph grouped{};

    // O(1) epoch-stamped BFS scratch buffers
    uint32_t visit_epoch = 0;
    std::array<uint32_t, kChainNodes> visited_off{};
    std::array<uint32_t, kChainNodes> visited_on{};
    std::array<int8_t, kChainNodes> dist_off{};
    std::array<int8_t, kChainNodes> dist_on{};
    std::array<int16_t, kChainNodes> parent_off{};
    std::array<int16_t, kChainNodes> parent_on{};
    SmallVec<uint16_t, kChainNodes> frontier{};
    SmallVec<uint16_t, kChainNodes> next_on{};
    SmallVec<uint16_t, kChainNodes> next_off{};
    SmallVec<uint16_t, kChainNodes> cnl_revisit{};
    SmallVec<uint16_t, kChainNodes> endpoints{};

    // Pre-reserved reusable ALS & CSR RCC adjacency vectors
    std::vector<RawAlsEntry> raw_als{};
    std::vector<Als> als_list{};
    std::vector<RccPair> rcc_pairs{};
    std::vector<uint32_t> rcc_deg{};
    std::vector<uint32_t> rcc_offsets{};
    std::vector<uint32_t> rcc_cursor{};
    std::vector<RccEdge> rcc_edges{};

    // Lazy build flags for the current board stall
    bool has_graph = false;
    bool has_als = false;
    bool has_rcc_adj = false;

    Tier4Workspace() {
        raw_als.reserve(1024);
        als_list.reserve(1024);
        rcc_pairs.reserve(4096);
        rcc_deg.reserve(1024);
        rcc_offsets.reserve(1025);
        rcc_cursor.reserve(1025);
        rcc_edges.reserve(8192);
    }

    /// Clear lazy view flags before scanning Tier 4 on a new board state.
    void reset_for_step() noexcept {
        has_graph = false;
        has_als = false;
        has_rcc_adj = false;
    }

    bool has_graph_built() const noexcept { return has_graph; }
    bool has_als_built() const noexcept { return has_als; }
    bool has_rcc_built() const noexcept { return has_rcc_adj; }

    uint32_t next_epoch() noexcept {
        if (visit_epoch >= 0xFFFFFFFEu) {
            visited_off.fill(0);
            visited_on.fill(0);
            visit_epoch = 0;
        }
        return ++visit_epoch;
    }
};

/// Lazy builders (populate workspace fields on demand; exposed for unit tests).
void ensure_link_graph(const Board& board, Tier4Workspace& ws) noexcept;
void ensure_als_list(const Board& board, Tier4Workspace& ws);
void ensure_rcc_adj(const Board& board, Tier4Workspace& ws);
void build_grouped_digit_graph(
    const Board& board,
    uint8_t digit,
    CellMask cand_mask_d,
    GroupedDigitGraph& out) noexcept;

/// Individual Tier 4 detectors (canonical SCAN_ORDER per Design.md §4).
bool find_x_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail = nullptr);

bool find_grouped_x_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail = nullptr);

bool find_xy_chain(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail = nullptr);

bool find_aic(
    const Board& board,
    Tier4Workspace& ws,
    uint8_t max_depth,
    Step& out,
    std::string* detail = nullptr);

bool find_als_xz(
    const Board& board,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail = nullptr);

bool find_sue_de_coq(
    const Board& board,
    Step& out,
    std::string* detail = nullptr);

bool find_als_xy_wing(
    const Board& board,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail = nullptr);

/// Direct chain BFS entry point using pre-populated ws.graph (for synthetic unit tests).
bool find_chain_on_graph(
    const Board& board,
    Tier4Workspace& ws,
    ChainMode mode,
    uint8_t max_depth,
    Step& out,
    std::string* detail = nullptr);

/// Run all Tier 4 detectors in canonical SCAN_ORDER after calling ws.reset_for_step().
bool find_tier4(
    const Board& board,
    const ScorerConfig& config,
    Tier4Workspace& ws,
    Step& out,
    std::string* detail = nullptr);

}  // namespace sudoku

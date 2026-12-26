#pragma once

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#include "storage/sdkb.hpp"

namespace sudoku {

/// Frozen 32-bit technique_mask bit indices (Design.md §4).
enum class Tech : uint8_t {
    // Tier 1: Direct Placements
    FULL_HOUSE = 0,
    NAKED_SINGLE = 1,
    HIDDEN_SINGLE = 2,

    // Tier 2: Single-Unit Eliminations
    POINTING_PAIR_TRIPLE = 3,
    BOX_LINE_REDUCTION = 4,
    NAKED_PAIR = 5,
    HIDDEN_PAIR = 6,
    NAKED_TRIPLE = 7,
    HIDDEN_TRIPLE = 8,

    // Tier 3: Fixed Cross-Unit Patterns
    UNIQUE_RECTANGLE = 9,  // BUG+1, UR Types 1-6, Hidden UR & 6-Cell Unique Loop
    NAKED_QUAD = 10,
    HIDDEN_QUAD = 11,
    SKYSCRAPER = 12,
    X_WING = 13,
    TWO_STRING_KITE = 14,
    EMPTY_RECTANGLE = 15,
    W_WING = 16,
    XY_WING = 17,
    SWORDFISH = 18,
    XYZ_WING = 19,       // XYZ-Wing & WXYZ-Wing
    FINNED_X_WING = 20,  // Finned/Sashimi X-Wing & Swordfish
    JELLYFISH = 21,

    // Tier 4: Dynamic Chains, ALS & Sue de Coq
    X_CHAIN = 22,
    XY_CHAIN = 23,
    AIC = 24,
    ALS_XZ = 25,
    ALS_XY_WING = 26,
    SUE_DE_COQ = 27,

    // Tier 5: Cutoff
    TIER5_CUTOFF = 31,
};

constexpr uint32_t tech_bit(Tech t) noexcept {
    return uint32_t{1} << static_cast<uint8_t>(t);
}

constexpr uint8_t tech_tier(Tech t) noexcept {
    switch (t) {
        case Tech::FULL_HOUSE:
        case Tech::NAKED_SINGLE:
        case Tech::HIDDEN_SINGLE:
            return 1;
        case Tech::POINTING_PAIR_TRIPLE:
        case Tech::BOX_LINE_REDUCTION:
        case Tech::NAKED_PAIR:
        case Tech::HIDDEN_PAIR:
        case Tech::NAKED_TRIPLE:
        case Tech::HIDDEN_TRIPLE:
            return 2;
        case Tech::UNIQUE_RECTANGLE:
        case Tech::NAKED_QUAD:
        case Tech::HIDDEN_QUAD:
        case Tech::SKYSCRAPER:
        case Tech::X_WING:
        case Tech::TWO_STRING_KITE:
        case Tech::EMPTY_RECTANGLE:
        case Tech::W_WING:
        case Tech::XY_WING:
        case Tech::SWORDFISH:
        case Tech::XYZ_WING:
        case Tech::FINNED_X_WING:
        case Tech::JELLYFISH:
            return 3;
        case Tech::X_CHAIN:
        case Tech::XY_CHAIN:
        case Tech::AIC:
        case Tech::ALS_XZ:
        case Tech::ALS_XY_WING:
        case Tech::SUE_DE_COQ:
            return 4;
        case Tech::TIER5_CUTOFF:
            return 5;
    }
    return 0;
}

constexpr std::string_view tech_name(Tech t) noexcept {
    switch (t) {
        case Tech::FULL_HOUSE: return "FULL_HOUSE";
        case Tech::NAKED_SINGLE: return "NAKED_SINGLE";
        case Tech::HIDDEN_SINGLE: return "HIDDEN_SINGLE";
        case Tech::POINTING_PAIR_TRIPLE: return "POINTING_PAIR_TRIPLE";
        case Tech::BOX_LINE_REDUCTION: return "BOX_LINE_REDUCTION";
        case Tech::NAKED_PAIR: return "NAKED_PAIR";
        case Tech::HIDDEN_PAIR: return "HIDDEN_PAIR";
        case Tech::NAKED_TRIPLE: return "NAKED_TRIPLE";
        case Tech::HIDDEN_TRIPLE: return "HIDDEN_TRIPLE";
        case Tech::UNIQUE_RECTANGLE: return "UNIQUE_RECTANGLE";
        case Tech::NAKED_QUAD: return "NAKED_QUAD";
        case Tech::HIDDEN_QUAD: return "HIDDEN_QUAD";
        case Tech::SKYSCRAPER: return "SKYSCRAPER";
        case Tech::X_WING: return "X_WING";
        case Tech::TWO_STRING_KITE: return "TWO_STRING_KITE";
        case Tech::EMPTY_RECTANGLE: return "EMPTY_RECTANGLE";
        case Tech::W_WING: return "W_WING";
        case Tech::XY_WING: return "XY_WING";
        case Tech::SWORDFISH: return "SWORDFISH";
        case Tech::XYZ_WING: return "XYZ_WING";
        case Tech::FINNED_X_WING: return "FINNED_X_WING";
        case Tech::JELLYFISH: return "JELLYFISH";
        case Tech::X_CHAIN: return "X_CHAIN";
        case Tech::XY_CHAIN: return "XY_CHAIN";
        case Tech::AIC: return "AIC";
        case Tech::ALS_XZ: return "ALS_XZ";
        case Tech::ALS_XY_WING: return "ALS_XY_WING";
        case Tech::SUE_DE_COQ: return "SUE_DE_COQ";
        case Tech::TIER5_CUTOFF: return "TIER5_CUTOFF";
    }
    return "UNKNOWN";
}

inline constexpr std::array<Tech, 29> ALL_TECHS = {
    Tech::FULL_HOUSE,
    Tech::NAKED_SINGLE,
    Tech::HIDDEN_SINGLE,
    Tech::POINTING_PAIR_TRIPLE,
    Tech::BOX_LINE_REDUCTION,
    Tech::NAKED_PAIR,
    Tech::HIDDEN_PAIR,
    Tech::NAKED_TRIPLE,
    Tech::HIDDEN_TRIPLE,
    Tech::UNIQUE_RECTANGLE,
    Tech::NAKED_QUAD,
    Tech::HIDDEN_QUAD,
    Tech::SKYSCRAPER,
    Tech::X_WING,
    Tech::TWO_STRING_KITE,
    Tech::EMPTY_RECTANGLE,
    Tech::W_WING,
    Tech::XY_WING,
    Tech::SWORDFISH,
    Tech::XYZ_WING,
    Tech::FINNED_X_WING,
    Tech::JELLYFISH,
    Tech::X_CHAIN,
    Tech::XY_CHAIN,
    Tech::AIC,
    Tech::ALS_XZ,
    Tech::ALS_XY_WING,
    Tech::SUE_DE_COQ,
    Tech::TIER5_CUTOFF,
};

/// Fixed-capacity stack-allocated vector (zero heap allocations in the hot path).
template <typename T, std::size_t Cap>
class SmallVec {
public:
    constexpr void clear() noexcept { size_ = 0; }
    constexpr bool empty() const noexcept { return size_ == 0; }
    constexpr std::size_t size() const noexcept { return size_; }
    static constexpr std::size_t capacity() noexcept { return Cap; }

    constexpr void push_back(const T& v) noexcept {
        assert(size_ < Cap);
        data_[size_++] = v;
    }

    constexpr T& operator[](std::size_t i) noexcept { return data_[i]; }
    constexpr const T& operator[](std::size_t i) const noexcept { return data_[i]; }

    constexpr T* begin() noexcept { return data_.data(); }
    constexpr T* end() noexcept { return data_.data() + size_; }
    constexpr const T* begin() const noexcept { return data_.data(); }
    constexpr const T* end() const noexcept { return data_.data() + size_; }

private:
    std::array<T, Cap> data_{};
    std::size_t size_ = 0;
};

struct CellDigit {
    uint8_t cell = 0;
    uint8_t digit = 0;

    constexpr bool operator==(const CellDigit&) const noexcept = default;
};

/// Single logical solving step returned by a technique detector (zero heap allocations).
struct Step {
    Tech tech = Tech::FULL_HOUSE;
    uint8_t tier = 0;
    SmallVec<CellDigit, 8> placements{};
    SmallVec<CellDigit, 256> eliminations{};

    constexpr void reset(Tech t, uint8_t tr) noexcept {
        tech = t;
        tier = tr;
        placements.clear();
        eliminations.clear();
    }
};

struct TraceEntry {
    Step step{};
    std::string detail;
};

struct ScorerConfig {
    bool allow_uniqueness = true;
    bool hidden_single_first = false;
    uint8_t max_aic_depth = 12;
    std::array<uint16_t, 6> upgrade_thresh = {0, 0, 8, 5, 9, 0};
    bool debug_verify_with_oracle = false;
    bool record_trace = false;
};

struct ScoreResult {
    uint8_t final_tier = 0;
    uint8_t base_tier = 0;
    std::array<uint16_t, 6> stalls{};
    uint32_t technique_mask = 0;
    uint32_t fill_steps = 0;
    uint32_t elim_steps = 0;
    uint32_t cands_removed = 0;
    bool solved = false;
    bool invalid = false;
    std::vector<TraceEntry> trace{};

    constexpr uint32_t total_steps() const noexcept {
        return fill_steps + elim_steps;
    }

    constexpr Payload payload() const noexcept {
        if (invalid) return Payload{0, 0, 0, 0};
        return Payload{
            final_tier,
            static_cast<uint16_t>(base_tier),
            stalls[base_tier],
            technique_mask,
        };
    }
};

class OracleViolationError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

class InvalidPuzzleError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

}  // namespace sudoku

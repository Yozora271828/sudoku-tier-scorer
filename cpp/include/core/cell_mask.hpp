#pragma once

#include <bit>
#include <cstdint>

namespace sudoku {

/// Portable 81-bit cell bitmask (cells 0..63 in lo, cells 64..80 in low 17 bits of hi).
struct CellMask {
    uint64_t lo = 0;
    uint32_t hi = 0;

    static constexpr uint32_t kHiMask = (uint32_t{1} << 17) - 1u;

    static constexpr CellMask empty() noexcept { return {0, 0}; }
    static constexpr CellMask all() noexcept { return {~uint64_t{0}, kHiMask}; }

    static constexpr CellMask bit(uint8_t cell) noexcept {
        if (cell < 64) {
            return {uint64_t{1} << cell, 0u};
        }
        return {0u, uint32_t{1} << (cell - 64)};
    }

    constexpr bool any() const noexcept { return (lo | static_cast<uint64_t>(hi)) != 0; }
    constexpr bool none() const noexcept { return !any(); }

    constexpr bool test(uint8_t cell) const noexcept {
        if (cell < 64) {
            return ((lo >> cell) & 1u) != 0;
        }
        return ((hi >> (cell - 64)) & 1u) != 0;
    }

    constexpr void set(uint8_t cell) noexcept {
        if (cell < 64) {
            lo |= (uint64_t{1} << cell);
        } else {
            hi |= (uint32_t{1} << (cell - 64));
        }
    }

    constexpr void clear(uint8_t cell) noexcept {
        if (cell < 64) {
            lo &= ~(uint64_t{1} << cell);
        } else {
            hi &= ~(uint32_t{1} << (cell - 64));
        }
    }

    constexpr int popcount() const noexcept {
        return std::popcount(lo) + std::popcount(hi);
    }

    /// Precondition: any() == true. Pops and returns lowest set cell index in 0..80.
    constexpr uint8_t pop_lsb() noexcept {
        if (lo != 0) {
            uint8_t c = static_cast<uint8_t>(std::countr_zero(lo));
            lo &= (lo - 1);
            return c;
        }
        uint8_t c = static_cast<uint8_t>(64 + std::countr_zero(hi));
        hi &= (hi - 1);
        return c;
    }

    constexpr CellMask operator&(CellMask o) const noexcept { return {lo & o.lo, hi & o.hi}; }
    constexpr CellMask operator|(CellMask o) const noexcept { return {lo | o.lo, hi | o.hi}; }
    constexpr CellMask operator^(CellMask o) const noexcept { return {lo ^ o.lo, hi ^ o.hi}; }
    constexpr CellMask operator~() const noexcept { return {~lo, (~hi) & kHiMask}; }

    constexpr CellMask& operator&=(CellMask o) noexcept {
        lo &= o.lo;
        hi &= o.hi;
        return *this;
    }
    constexpr CellMask& operator|=(CellMask o) noexcept {
        lo |= o.lo;
        hi |= o.hi;
        return *this;
    }
    constexpr CellMask& operator^=(CellMask o) noexcept {
        lo ^= o.lo;
        hi ^= o.hi;
        return *this;
    }

    constexpr bool operator==(CellMask o) const noexcept { return lo == o.lo && hi == o.hi; }
    constexpr bool operator!=(CellMask o) const noexcept { return !(*this == o); }

    /// Iterate all set cell indices in strictly ascending 0..80 order.
    template <class Fn>
    constexpr void for_each(Fn&& fn) const {
        uint64_t m_lo = lo;
        while (m_lo != 0) {
            uint8_t c = static_cast<uint8_t>(std::countr_zero(m_lo));
            m_lo &= (m_lo - 1);
            fn(c);
        }
        uint32_t m_hi = hi;
        while (m_hi != 0) {
            uint8_t c = static_cast<uint8_t>(64 + std::countr_zero(m_hi));
            m_hi &= (m_hi - 1);
            fn(c);
        }
    }
};

/// Count set candidate bits in a 9-bit mask.
constexpr int popcount9(uint16_t mask) noexcept {
    return std::popcount(static_cast<unsigned>(mask));
}

/// Return lowest set digit (1..9) for non-zero 9-bit candidate mask, or 0 if empty.
constexpr uint8_t lsb_digit(uint16_t mask) noexcept {
    return mask == 0 ? 0 : static_cast<uint8_t>(std::countr_zero(static_cast<unsigned>(mask)) + 1);
}

/// Iterate set digits (1..9) of a 9-bit candidate mask in strictly ascending order.
template <class Fn>
constexpr void for_each_digit(uint16_t mask, Fn&& fn) {
    unsigned m = mask;
    while (m != 0) {
        uint8_t d = static_cast<uint8_t>(std::countr_zero(m) + 1);
        m &= (m - 1);
        fn(d);
    }
}

}  // namespace sudoku

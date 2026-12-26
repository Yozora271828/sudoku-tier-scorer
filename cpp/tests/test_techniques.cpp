#include <algorithm>
#include <array>
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include "core/board.hpp"
#include "core/tables.hpp"
#include "scorer/engine.hpp"
#include "scorer/tier1.hpp"
#include "scorer/tier2.hpp"
#include "scorer/tier3.hpp"
#include "scorer/tier4.hpp"
#include "storage/sdkb.hpp"

using namespace sudoku;

#define CHECK(cond)                                                                        \
    do {                                                                                   \
        if (!(cond)) {                                                                     \
            std::cerr << "CHECK FAILED at " << __FILE__ << ":" << __LINE__ << ": " #cond   \
                      << "\n";                                                             \
            return 1;                                                                      \
        }                                                                                  \
    } while (0)

namespace {

constexpr uint8_t rc(int r, int c) noexcept {
    return static_cast<uint8_t>(r * 9 + c);
}

uint16_t dmask(std::initializer_list<int> ds) noexcept {
    uint16_t m = 0;
    for (int d : ds) m |= BIT[d];
    return m;
}

Board make_board(
    uint16_t default_cands,
    std::initializer_list<std::pair<uint8_t, uint16_t>> overrides = {},
    std::initializer_list<std::pair<uint8_t, uint8_t>> placed = {}) {
    std::array<uint8_t, kCells> vals{};
    std::array<uint16_t, kCells> cms{};
    cms.fill(default_cands);
    for (auto [c, m] : overrides) cms[c] = m;
    for (auto [c, v] : placed) {
        vals[c] = v;
        cms[c] = 0;
    }
    Board b{};
    Board::from_candidates(vals, cms, b);
    return b;
}

bool has_elim(const Step& s, uint8_t cell, uint8_t digit) {
    for (auto cd : s.eliminations) {
        if (cd.cell == cell && cd.digit == digit) return true;
    }
    return false;
}

int test_tier1() {
    Step s{};
    std::string detail;

    // Full House in row 0
    auto b_fh = make_board(
        kAllCands,
        {{rc(0, 8), dmask({9})}},
        {{uint8_t{0}, uint8_t{1}}, {uint8_t{1}, uint8_t{2}}, {uint8_t{2}, uint8_t{3}},
         {uint8_t{3}, uint8_t{4}}, {uint8_t{4}, uint8_t{5}}, {uint8_t{5}, uint8_t{6}},
         {uint8_t{6}, uint8_t{7}}, {uint8_t{7}, uint8_t{8}}});
    CHECK(find_full_house(b_fh, s, &detail));
    CHECK(s.tech == Tech::FULL_HOUSE && s.tier == 1);
    CHECK(s.placements.size() == 1 && s.placements[0] == (CellDigit{rc(0, 8), 9}));

    // Naked Single
    auto b_ns = make_board(dmask({1, 2, 3}), {{rc(2, 3), dmask({7})}});
    CHECK(find_naked_single(b_ns, s, &detail));
    CHECK(s.tech == Tech::NAKED_SINGLE && s.placements[0] == (CellDigit{rc(2, 3), 7}));

    // Hidden Single in row 0
    auto b_hs = make_board(dmask({1, 2, 3}));
    for (int c = 0; c < 9; ++c) b_hs.cands[rc(0, c)] = dmask({1, 2});
    b_hs.cands[rc(0, 4)] = dmask({1, 2, 9});
    CHECK(find_hidden_single(b_hs, s, &detail));
    CHECK(s.tech == Tech::HIDDEN_SINGLE && s.placements[0] == (CellDigit{rc(0, 4), 9}));
    return 0;
}

int test_tier2() {
    Step s{};
    std::string detail;

    // Pointing Pair in box 0 -> row 0
    auto b_pt = make_board(dmask({1, 2}));
    b_pt.cands[rc(0, 0)] = dmask({1, 2, 5});
    b_pt.cands[rc(0, 1)] = dmask({1, 2, 5});
    b_pt.cands[rc(0, 5)] = dmask({1, 2, 5});
    CHECK(find_pointing(b_pt, s, &detail));
    CHECK(s.tech == Tech::POINTING_PAIR_TRIPLE && s.eliminations.size() == 1);
    CHECK(has_elim(s, rc(0, 5), 5));

    // Box/Line Reduction in row 0 -> box 0
    auto b_bl = make_board(dmask({1, 2}));
    b_bl.cands[rc(0, 0)] = dmask({1, 2, 6});
    b_bl.cands[rc(0, 2)] = dmask({1, 2, 6});
    b_bl.cands[rc(2, 1)] = dmask({1, 2, 6});
    CHECK(find_box_line(b_bl, s, &detail));
    CHECK(s.tech == Tech::BOX_LINE_REDUCTION && s.eliminations.size() == 1);
    CHECK(has_elim(s, rc(2, 1), 6));

    // Naked Pair (single-unit scope: row 0 only, does NOT eliminate box peer r2c1 in same step)
    auto b_np = make_board(dmask({4, 5, 6}));
    b_np.cands[rc(0, 0)] = dmask({1, 2});
    b_np.cands[rc(0, 1)] = dmask({1, 2});
    b_np.cands[rc(0, 5)] = dmask({1, 4, 5});
    b_np.cands[rc(1, 0)] = dmask({1, 4, 5});
    CHECK(find_naked_subset(b_np, 2, s, &detail));
    CHECK(s.tech == Tech::NAKED_PAIR && s.eliminations.size() == 1);
    CHECK(has_elim(s, rc(0, 5), 1));
    CHECK(!has_elim(s, rc(1, 0), 1));

    // Hidden Pair in row 0
    auto b_hp = make_board(dmask({1, 2, 3, 4}));
    b_hp.cands[rc(0, 2)] = dmask({1, 2, 8, 9});
    b_hp.cands[rc(0, 7)] = dmask({1, 3, 8, 9});
    CHECK(find_hidden_subset(b_hp, 2, s, &detail));
    CHECK(s.tech == Tech::HIDDEN_PAIR);
    CHECK(has_elim(s, rc(0, 2), 1) && has_elim(s, rc(0, 2), 2));
    CHECK(has_elim(s, rc(0, 7), 1) && has_elim(s, rc(0, 7), 3));

    // Naked Triple in row 0
    auto b_nt = make_board(dmask({5, 6, 7}));
    b_nt.cands[rc(0, 0)] = dmask({1, 2});
    b_nt.cands[rc(0, 1)] = dmask({2, 3});
    b_nt.cands[rc(0, 2)] = dmask({1, 3});
    b_nt.cands[rc(0, 6)] = dmask({2, 5, 6});
    CHECK(find_naked_subset(b_nt, 3, s, &detail));
    CHECK(s.tech == Tech::NAKED_TRIPLE && s.eliminations.size() == 1 && has_elim(s, rc(0, 6), 2));

    // Hidden Triple in row 0
    auto b_ht = make_board(dmask({1, 2, 3, 4}));
    b_ht.cands[rc(0, 0)] = dmask({1, 7, 8});
    b_ht.cands[rc(0, 3)] = dmask({2, 8, 9});
    b_ht.cands[rc(0, 6)] = dmask({3, 7, 9});
    CHECK(find_hidden_subset(b_ht, 3, s, &detail));
    CHECK(s.tech == Tech::HIDDEN_TRIPLE && s.eliminations.size() == 3);
    return 0;
}

int test_tier3_fish_and_chains() {
    Step s{};
    std::string detail;

    // X-Wing on d=5 in r1,r4 -> c1,c4
    auto b_xw = make_board(dmask({1, 2}));
    b_xw.cands[rc(0, 0)] |= BIT[5];
    b_xw.cands[rc(0, 3)] |= BIT[5];
    b_xw.cands[rc(3, 0)] |= BIT[5];
    b_xw.cands[rc(3, 3)] |= BIT[5];
    b_xw.cands[rc(6, 0)] |= BIT[5];
    CHECK(find_x_wing(b_xw, s, &detail));
    CHECK(s.tech == Tech::X_WING && s.eliminations.size() == 1 && has_elim(s, rc(6, 0), 5));

    // Swordfish on d=4 in r0,r3,r6 -> c0,c3,c6
    auto b_sf = make_board(dmask({1, 2}));
    b_sf.cands[rc(0, 0)] |= BIT[4]; b_sf.cands[rc(0, 3)] |= BIT[4];
    b_sf.cands[rc(3, 3)] |= BIT[4]; b_sf.cands[rc(3, 6)] |= BIT[4];
    b_sf.cands[rc(6, 0)] |= BIT[4]; b_sf.cands[rc(6, 6)] |= BIT[4];
    b_sf.cands[rc(8, 3)] |= BIT[4];
    CHECK(find_swordfish(b_sf, s, &detail));
    CHECK(s.tech == Tech::SWORDFISH && s.eliminations.size() == 1 && has_elim(s, rc(8, 3), 4));

    // Jellyfish on d=7 in r0,r2,r4,r6 -> c0,c2,c4,c6
    auto b_jf = make_board(dmask({1, 2}));
    b_jf.cands[rc(0, 0)] |= BIT[7]; b_jf.cands[rc(0, 2)] |= BIT[7];
    b_jf.cands[rc(2, 2)] |= BIT[7]; b_jf.cands[rc(2, 4)] |= BIT[7];
    b_jf.cands[rc(4, 4)] |= BIT[7]; b_jf.cands[rc(4, 6)] |= BIT[7];
    b_jf.cands[rc(6, 0)] |= BIT[7]; b_jf.cands[rc(6, 6)] |= BIT[7];
    b_jf.cands[rc(8, 4)] |= BIT[7];
    CHECK(find_jellyfish(b_jf, s, &detail));
    CHECK(s.tech == Tech::JELLYFISH && s.eliminations.size() == 1 && has_elim(s, rc(8, 4), 7));

    // Finned X-Wing on d=5: r0={c0,c3}, r3={c0,c3,c4(fin in b4)} -> elim r4c3 (in b4 & c3)
    auto b_fxw = make_board(dmask({1, 2}));
    b_fxw.cands[rc(0, 0)] |= BIT[5]; b_fxw.cands[rc(0, 3)] |= BIT[5];
    b_fxw.cands[rc(3, 0)] |= BIT[5]; b_fxw.cands[rc(3, 3)] |= BIT[5]; b_fxw.cands[rc(3, 4)] |= BIT[5];
    b_fxw.cands[rc(4, 3)] |= BIT[5];
    b_fxw.cands[rc(7, 3)] |= BIT[5];  // outside fin box -> must NOT be eliminated
    CHECK(find_finned_x_wing(b_fxw, s, &detail));
    CHECK(s.tech == Tech::FINNED_X_WING && s.eliminations.size() == 1 && has_elim(s, rc(4, 3), 5));
    CHECK(detail.find("Finned X-Wing") != std::string::npos);

    // Sashimi X-Wing: remove r3c3 so overlap misses c3 in fin stack -> Sashimi
    b_fxw.cands[rc(3, 3)] &= static_cast<uint16_t>(~BIT[5]);
    CHECK(find_finned_x_wing(b_fxw, s, &detail));
    CHECK(s.tech == Tech::FINNED_X_WING && s.eliminations.size() == 1 && has_elim(s, rc(4, 3), 5));
    CHECK(detail.find("Sashimi X-Wing") != std::string::npos);

    // Finned Swordfish on d=3: r0={c0,c3}, r3={c3,c6}, r6={c0,c6,c7(fin in b8)} -> elim r7c6
    auto b_fsf = make_board(dmask({1, 2}));
    b_fsf.cands[rc(0, 0)] |= BIT[3]; b_fsf.cands[rc(0, 3)] |= BIT[3];
    b_fsf.cands[rc(3, 3)] |= BIT[3]; b_fsf.cands[rc(3, 6)] |= BIT[3];
    b_fsf.cands[rc(6, 0)] |= BIT[3]; b_fsf.cands[rc(6, 6)] |= BIT[3]; b_fsf.cands[rc(6, 7)] |= BIT[3];
    b_fsf.cands[rc(7, 6)] |= BIT[3];
    CHECK(find_finned_swordfish(b_fsf, s, &detail));
    CHECK(s.tech == Tech::FINNED_X_WING && s.eliminations.size() == 1 && has_elim(s, rc(7, 6), 3));
    CHECK(detail.find("Finned Swordfish") != std::string::npos);

    // Skyscraper on d=6: r0={c0,c4}, r4={c0,c5}; roofs r0c4 & r4c5 share peers r0c5, r4c4
    auto b_sky = make_board(dmask({1, 2}));
    b_sky.cands[rc(0, 0)] |= BIT[6]; b_sky.cands[rc(0, 4)] |= BIT[6];
    b_sky.cands[rc(4, 0)] |= BIT[6]; b_sky.cands[rc(4, 5)] |= BIT[6];
    b_sky.cands[rc(3, 4)] |= BIT[6];  // sees r0c4 (col 4) and r4c5 (box 4)
    CHECK(find_skyscraper(b_sky, s, &detail));
    CHECK(s.tech == Tech::SKYSCRAPER && s.eliminations.size() == 1 && has_elim(s, rc(3, 4), 6));

    // 2-String Kite on d=8: r0={c0,c5}, c1={r1,r6} meeting in b0 -> elim r6c5
    auto b_kite = make_board(dmask({1, 2}));
    b_kite.cands[rc(0, 0)] |= BIT[8]; b_kite.cands[rc(0, 5)] |= BIT[8];
    b_kite.cands[rc(1, 1)] |= BIT[8]; b_kite.cands[rc(6, 1)] |= BIT[8];
    b_kite.cands[rc(6, 5)] |= BIT[8];
    CHECK(find_two_string_kite(b_kite, s, &detail));
    CHECK(s.tech == Tech::TWO_STRING_KITE && s.eliminations.size() == 1 && has_elim(s, rc(6, 5), 8));

    // Empty Rectangle on d=9: b0 has ER at (r0, c0) via r0c1 & r1c0; row pair r5={c0,c6} -> elim r0c6
    auto b_er = make_board(dmask({1, 2}));
    b_er.cands[rc(0, 1)] |= BIT[9]; b_er.cands[rc(1, 0)] |= BIT[9];
    b_er.cands[rc(5, 0)] |= BIT[9]; b_er.cands[rc(5, 6)] |= BIT[9];
    b_er.cands[rc(0, 6)] |= BIT[9];
    CHECK(find_empty_rectangle(b_er, s, &detail));
    CHECK(s.tech == Tech::EMPTY_RECTANGLE && s.eliminations.size() == 1 && has_elim(s, rc(0, 6), 9));

    return 0;
}

int test_tier3_wings_and_quads() {
    Step s{};
    std::string detail;

    // XY-Wing: pivot r0c0={1,2}, w1 r0c5={1,3}, w2 r5c0={2,3} -> elim 3 from r5c5
    auto b_xy = make_board(dmask({4, 5, 6}));
    b_xy.cands[rc(0, 0)] = dmask({1, 2});
    b_xy.cands[rc(0, 5)] = dmask({1, 3});
    b_xy.cands[rc(5, 0)] = dmask({2, 3});
    b_xy.cands[rc(5, 5)] = dmask({3, 4, 5});
    CHECK(find_xy_wing(b_xy, s, &detail));
    CHECK(s.tech == Tech::XY_WING && s.eliminations.size() == 1 && has_elim(s, rc(5, 5), 3));

    // W-Wing: c1=r0c0={1,2}, c2=r4c4={1,2}; strong link on 1 in r8={r8c0,r8c4} -> elim 2 from r0c4,r4c0
    auto b_ww = make_board(dmask({3, 4, 5}));
    b_ww.cands[rc(0, 0)] = dmask({1, 2});
    b_ww.cands[rc(4, 4)] = dmask({1, 2});
    b_ww.cands[rc(8, 0)] = dmask({1, 3, 4});
    b_ww.cands[rc(8, 4)] = dmask({1, 3, 5});
    b_ww.cands[rc(0, 4)] = dmask({2, 3, 4});
    CHECK(find_w_wing(b_ww, s, &detail));
    CHECK(s.tech == Tech::W_WING && s.eliminations.size() == 1 && has_elim(s, rc(0, 4), 2));

    // XYZ-Wing: pivot r0c0={1,2,3}, w1 r0c2={1,3}, w2 r4c0={2,3} -> elim 3 from r1c0
    auto b_xyz = make_board(dmask({4, 5, 6}));
    b_xyz.cands[rc(0, 0)] = dmask({1, 2, 3});
    b_xyz.cands[rc(0, 2)] = dmask({1, 3});
    b_xyz.cands[rc(4, 0)] = dmask({2, 3});
    b_xyz.cands[rc(1, 0)] = dmask({3, 4, 5});
    CHECK(find_xyz_wing(b_xyz, s, &detail));
    CHECK(s.tech == Tech::XYZ_WING && s.eliminations.size() == 1 && has_elim(s, rc(1, 0), 3));

    // WXYZ-Wing: pivot r0c0={1,2,3}, w1 r0c1={1,4}, w2 r0c2={2,4}, w3 r4c0={3,4}
    // 1,2,3 restricted (all see each other); 4 is non-restricted (r0c1/r0c2 don't see r4c0) -> elim 4 from r1c0
    auto b_wxyz = make_board(dmask({5, 6, 7}));
    b_wxyz.cands[rc(0, 0)] = dmask({1, 2, 3});
    b_wxyz.cands[rc(0, 1)] = dmask({1, 4});
    b_wxyz.cands[rc(0, 2)] = dmask({2, 4});
    b_wxyz.cands[rc(4, 0)] = dmask({3, 4});
    b_wxyz.cands[rc(1, 0)] = dmask({4, 5, 6});
    CHECK(find_wxyz_wing(b_wxyz, s, &detail));
    CHECK(s.tech == Tech::XYZ_WING && s.eliminations.size() == 1 && has_elim(s, rc(1, 0), 4));
    CHECK(detail.find("WXYZ-Wing") != std::string::npos);

    // Naked Quad must NOT trigger WXYZ-Wing (0 non-restricted digits), MUST trigger find_naked_quad
    auto b_nq = make_board(dmask({5, 6, 7}));
    b_nq.cands[rc(0, 0)] = dmask({1, 2});
    b_nq.cands[rc(0, 1)] = dmask({2, 3});
    b_nq.cands[rc(0, 2)] = dmask({3, 4});
    b_nq.cands[rc(0, 3)] = dmask({1, 4});
    b_nq.cands[rc(0, 7)] = dmask({1, 5, 6});
    CHECK(!find_wxyz_wing(b_nq, s, &detail));
    CHECK(find_naked_quad(b_nq, s, &detail));
    CHECK(s.tech == Tech::NAKED_QUAD && s.eliminations.size() == 1 && has_elim(s, rc(0, 7), 1));

    // Hidden Quad in row 0
    auto b_hq = make_board(dmask({1, 2, 3, 4, 5}));
    b_hq.cands[rc(0, 0)] = dmask({1, 6, 7});
    b_hq.cands[rc(0, 2)] = dmask({2, 7, 8});
    b_hq.cands[rc(0, 5)] = dmask({3, 8, 9});
    b_hq.cands[rc(0, 8)] = dmask({4, 6, 9});
    CHECK(find_hidden_quad(b_hq, s, &detail));
    CHECK(s.tech == Tech::HIDDEN_QUAD && s.eliminations.size() == 4);

    return 0;
}

int test_tier3_uniqueness() {
    Step s{};
    std::string detail;

    // UR Type 1: rect (r0c0, r0c1, r3c0, r3c1) in boxes 0 & 3
    auto b_ur1 = make_board(dmask({5, 6, 7}));
    b_ur1.cands[rc(0, 0)] = dmask({1, 2});
    b_ur1.cands[rc(0, 1)] = dmask({1, 2});
    b_ur1.cands[rc(3, 0)] = dmask({1, 2});
    b_ur1.cands[rc(3, 1)] = dmask({1, 2, 8});
    CHECK(find_unique_rectangle(b_ur1, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.eliminations.size() == 2);
    CHECK(has_elim(s, rc(3, 1), 1) && has_elim(s, rc(3, 1), 2));
    CHECK(detail.find("UR Type 1") != std::string::npos);

    // UR Type 2: roofs r3c0, r3c1 both {1,2,8} -> elim 8 from r3c5
    auto b_ur2 = make_board(dmask({5, 6, 7}));
    b_ur2.cands[rc(0, 0)] = dmask({1, 2});
    b_ur2.cands[rc(0, 1)] = dmask({1, 2});
    b_ur2.cands[rc(3, 0)] = dmask({1, 2, 8});
    b_ur2.cands[rc(3, 1)] = dmask({1, 2, 8});
    b_ur2.cands[rc(3, 5)] = dmask({5, 6, 8});
    CHECK(find_unique_rectangle(b_ur2, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(3, 5), 8));
    CHECK(detail.find("UR Type 2") != std::string::npos);

    // UR Type 3: roofs r3c0={1,2,8}, r3c1={1,2,9}, partner r3c4={8,9} -> elim 8 from r3c7
    auto b_ur3 = make_board(dmask({5, 6, 7}));
    b_ur3.cands[rc(0, 0)] = dmask({1, 2});
    b_ur3.cands[rc(0, 1)] = dmask({1, 2});
    b_ur3.cands[rc(3, 0)] = dmask({1, 2, 8});
    b_ur3.cands[rc(3, 1)] = dmask({1, 2, 9});
    b_ur3.cands[rc(3, 4)] = dmask({8, 9});
    b_ur3.cands[rc(3, 7)] = dmask({5, 6, 8});
    CHECK(find_unique_rectangle(b_ur3, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(3, 7), 8));
    CHECK(detail.find("UR Type 3") != std::string::npos);

    // UR Type 4: roofs r3c0={1,2,8}, r3c1={1,2,9}, digit 1 confined to {r3c0,r3c1} in row 3 -> elim 2
    auto b_ur4 = make_board(dmask({5, 6, 7}));
    b_ur4.cands[rc(0, 0)] = dmask({1, 2});
    b_ur4.cands[rc(0, 1)] = dmask({1, 2});
    b_ur4.cands[rc(3, 0)] = dmask({1, 2, 8});
    b_ur4.cands[rc(3, 1)] = dmask({1, 2, 9});
    CHECK(find_unique_rectangle(b_ur4, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.eliminations.size() == 2);
    CHECK(has_elim(s, rc(3, 0), 2) && has_elim(s, rc(3, 1), 2));
    CHECK(detail.find("UR Type 4") != std::string::npos);

    // UR Type 5: diagonal roofs r0c1={1,2,8}, r3c0={1,2,8}, floors r0c0 & r3c1={1,2};
    // break strong links in rows/cols with extra 1,2 outside rect so Type 6/Hidden UR don't fire
    auto b_ur5 = make_board(dmask({1, 2, 5, 6}));
    b_ur5.cands[rc(0, 0)] = dmask({1, 2});
    b_ur5.cands[rc(0, 1)] = dmask({1, 2, 8});
    b_ur5.cands[rc(3, 0)] = dmask({1, 2, 8});
    b_ur5.cands[rc(3, 1)] = dmask({1, 2});
    b_ur5.cands[rc(0, 0)] = dmask({1, 2});
    b_ur5.cands[rc(3, 0)] = dmask({1, 2, 8});
    // Common peer of r0c1 and r3c0 outside rect: none unless 3-roof! Wait: r0c0 & r3c1 are in rect!
    // Use 3-roof UR Type 5: floor r0c0={1,2}; roofs r0c1, r3c0, r3c1 = {1,2,8}? Common peer of 3 roofs = r0c0 (in rect)!
    // Wait: for diagonal 2-roofs in SAME BAND? In UR_RECTS, r0c0,r0c1,r3c0,r3c1 has boxes 0 and 3.
    // Common peers of r0c1 and r3c0: r0c0 (rect), r3c1 (rect), r1c1? No, r1c1 doesn't see r3c0.
    // Use 3-roof? Wait: 2 diagonal roofs r0c0 and r1c3 (boxes 0 and 1): common peers are r0c3 (rect), r1c0 (rect),
    // r0c1,r0c2 (row 0, box 0 -> sees r0c0 in b0 and r1c3? No!). Wait: in boxes 0 and 1, r0c0 sees b0; r1c3 sees r1!
    // Cells in b0 on r1 = r1c1, r1c2! They see r0c0 (box 0) AND r1c3 (row 1)!
    auto b_ur5_b = make_board(dmask({1, 2, 5, 6}));
    b_ur5_b.cands[rc(0, 0)] = dmask({1, 2, 8});  // roof
    b_ur5_b.cands[rc(0, 3)] = dmask({1, 2});     // floor
    b_ur5_b.cands[rc(1, 0)] = dmask({1, 2});     // floor
    b_ur5_b.cands[rc(1, 3)] = dmask({1, 2, 8});  // roof
    b_ur5_b.cands[rc(1, 1)] = dmask({5, 6, 8});  // sees r0c0 (box 0) and r1c3 (row 1)
    CHECK(find_unique_rectangle(b_ur5_b, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(1, 1), 8));
    CHECK(detail.find("UR Type 5") != std::string::npos);

    // UR Type 6: diagonal floors r0c0, r3c1={1,2}; diagonal roofs r0c1={1,2,8}, r3c0={1,2,9};
    // strong link on 1 in r0 and r3
    auto b_ur6 = make_board(dmask({2, 5, 6}));
    b_ur6.cands[rc(0, 0)] = dmask({1, 2});
    b_ur6.cands[rc(0, 1)] = dmask({1, 2, 8});
    b_ur6.cands[rc(3, 0)] = dmask({1, 2, 9});
    b_ur6.cands[rc(3, 1)] = dmask({1, 2});
    CHECK(find_unique_rectangle(b_ur6, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.eliminations.size() == 2);
    CHECK(has_elim(s, rc(0, 1), 1) && has_elim(s, rc(3, 0), 1));
    CHECK(detail.find("UR Type 6") != std::string::npos);

    // Hidden UR: 1 floor r0c0={1,2}, 3 roofs; strong link on 1 in r3 and c1 at opposite r3c1 -> elim 2 at r3c1
    auto b_hur = make_board(dmask({2, 5, 6}));
    b_hur.cands[rc(0, 0)] = dmask({1, 2});
    b_hur.cands[rc(0, 1)] = dmask({1, 2, 7});
    b_hur.cands[rc(3, 0)] = dmask({1, 2, 8});
    b_hur.cands[rc(3, 1)] = dmask({1, 2, 9});
    b_hur.cands[rc(0, 5)] = dmask({1, 5, 6});  // break r0 strong link so Type 6 cannot apply
    b_hur.cands[rc(5, 0)] = dmask({1, 5, 6});  // break c0 strong link
    CHECK(find_unique_rectangle(b_hur, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.eliminations.size() == 1);
    CHECK(has_elim(s, rc(3, 1), 2));
    CHECK(detail.find("Hidden UR") != std::string::npos);

    // 6-Cell Unique Loop Type 1: valid 6-cycle
    // r0c0(E) - r0c3(O) - r3c3(E) - r3c6(O) - r6c6(E) - r6c0(O) - r0c0
    // Units: r0(E,O), r3(E,O), r6(E,O), c0(E,O), c3(O,E), c6(O,E), boxes: b0,b1,b4,b5,b8,b6?
    // Wait: every box must also have equal E and O (<=1 each)!
    // Use 3 boxes (b0, b1, b4):
    // v0=r0c0(E,b0) - v1=r0c3(O,b1) - v2=r1c3(E,b1) - v3=r1c4(O,b1? NO! b1 has 3!)
    // Valid 3-box 6-loop: boxes b0, b1, b3?
    // v0=r0c0(E, r0,c0,b0) - v1=r0c3(O, r0,c3,b1) - v2=r1c3(E, r1,c3,b1) -
    // v3=r1c1(O, r1,c1,b0) -> that's 4 cells!
    // Valid 6-cell loop across 3 boxes (b0, b1, b4) or 4 boxes?
    // Let's check:
    // r0c0(E: r0,c0,b0), r0c3(O: r0,c3,b1), r3c3(E: r3,c3,b4),
    // r3c4(O: r3,c4,b4), r1c4(E: r1,c4,b1), r1c0(O: r1,c0,b0)
    // Check counts:
    //   rows: r0(E,O), r1(E,O), r3(E,O) -> all 1E, 1O!
    //   cols: c0(E,O), c3(O,E), c4(O,E) -> all 1E, 1O!
    //   boxes: b0(E,O), b1(O,E), b4(E,O) -> all 1E, 1O!
    //   No 4-cell UR subset (pairs of rows/cols don't form a 2-box rect)!
    auto b_ul1 = make_board(dmask({5, 6, 7}));
    b_ul1.cands[rc(0, 0)] = dmask({1, 2});
    b_ul1.cands[rc(0, 3)] = dmask({1, 2});
    b_ul1.cands[rc(3, 3)] = dmask({1, 2});
    b_ul1.cands[rc(3, 4)] = dmask({1, 2});
    b_ul1.cands[rc(1, 4)] = dmask({1, 2});
    b_ul1.cands[rc(1, 0)] = dmask({1, 2, 8});  // single roof
    CHECK(find_unique_rectangle(b_ul1, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.eliminations.size() == 2);
    CHECK(has_elim(s, rc(1, 0), 1) && has_elim(s, rc(1, 0), 2));
    CHECK(detail.find("Unique Loop (6) Type 1") != std::string::npos);

    // UL-6 Type 2 (peering roofs r1c0 & r1c4 with same extra digit 8 -> elim 8 from r1c8)
    auto b_ul2 = b_ul1;
    b_ul2.cands[rc(1, 4)] = dmask({1, 2, 8});
    b_ul2.cands[rc(1, 8)] = dmask({5, 6, 8});
    CHECK(find_unique_rectangle(b_ul2, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(1, 8), 8));
    CHECK(detail.find("Unique Loop (6) Type 2") != std::string::npos);

    // UL-6 Type 3 (roofs r1c0={1,2,8}, r1c4={1,2,9}, partner r1c7={8,9} -> elim 8 from r1c8)
    auto b_ul3 = b_ul1;
    b_ul3.cands[rc(1, 4)] = dmask({1, 2, 9});
    b_ul3.cands[rc(1, 7)] = dmask({8, 9});
    b_ul3.cands[rc(1, 8)] = dmask({5, 6, 8});
    CHECK(find_unique_rectangle(b_ul3, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(1, 8), 8));
    CHECK(detail.find("Unique Loop (6) Type 3") != std::string::npos);

    // UL-6 Type 4 (roofs r1c0={1,2,8}, r1c4={1,2,9}; digit 1 confined to them in r1 -> elim 2)
    auto b_ul4 = b_ul1;
    b_ul4.cands[rc(1, 4)] = dmask({1, 2, 9});
    CHECK(find_unique_rectangle(b_ul4, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && has_elim(s, rc(1, 0), 2) && has_elim(s, rc(1, 4), 2));
    CHECK(detail.find("Unique Loop (6) Type 4") != std::string::npos);

    // NEGATIVE TEST: Reject invalid 4-in-one-box pseudo-6-loop!
    // Cycle: r0c0(E,b0) - r0c1(O,b0) - r1c1(E,b0) - r1c3(O,b1) - r2c3(E,b1) - r2c0(O,b0) - r0c0
    // Box b0 contains 4 cells (2 Even + 2 Odd) -> NOT a valid deadly pattern!
    auto b_pseudo = make_board(dmask({5, 6, 7}));
    b_pseudo.cands[rc(0, 0)] = dmask({1, 2});
    b_pseudo.cands[rc(0, 1)] = dmask({1, 2});
    b_pseudo.cands[rc(1, 1)] = dmask({1, 2});
    b_pseudo.cands[rc(1, 3)] = dmask({1, 2});
    b_pseudo.cands[rc(2, 3)] = dmask({1, 2});
    b_pseudo.cands[rc(2, 0)] = dmask({1, 2, 8});
    CHECK(!find_unique_rectangle(b_pseudo, s, &detail));

    // allow_uniqueness = false skips UR
    ScorerConfig cfg_no_ur{};
    cfg_no_ur.allow_uniqueness = false;
    CHECK(!find_tier3(b_ur1, cfg_no_ur, s, &detail));

    return 0;
}

int test_engine_guardrails_and_invalid() {
    const std::array<uint16_t, 6> th = {0, 0, 8, 5, 9, 0};
    CHECK(apply_upgrade(1, {0, 99, 0, 0, 0, 0}, th) == 1);
    CHECK(apply_upgrade(2, {0, 0, 7, 0, 0, 0}, th) == 2);
    CHECK(apply_upgrade(2, {0, 0, 8, 0, 0, 0}, th) == 3);
    CHECK(apply_upgrade(2, {0, 0, 50, 0, 0, 0}, th) == 3);
    CHECK(apply_upgrade(3, {0, 0, 20, 4, 0, 0}, th) == 3);
    CHECK(apply_upgrade(3, {0, 0, 0, 5, 0, 0}, th) == 4);
    CHECK(apply_upgrade(4, {0, 0, 20, 10, 8, 0}, th) == 4);
    CHECK(apply_upgrade(4, {0, 0, 0, 0, 9, 0}, th) == 5);
    CHECK(apply_upgrade(5, {0, 0, 0, 0, 0, 1}, th) == 5);

    // Easy Tier 1 puzzle with oracle + trace
    const auto easy = parse_grid_str(
        "530070000600195000098000060800060003400803001700020006060000280000419005000080079");
    ScorerConfig cfg{};
    cfg.debug_verify_with_oracle = true;
    cfg.record_trace = true;
    const auto res = score_puzzle(easy, cfg);
    CHECK(res.solved && !res.invalid);
    CHECK(res.base_tier == 1 && res.final_tier == 1);
    CHECK(res.elim_steps == 0 && res.cands_removed == 0);
    CHECK(res.trace.size() == res.total_steps());

    // hidden_single_first toggle
    ScorerConfig cfg_hs = cfg;
    cfg_hs.hidden_single_first = true;
    const auto res_hs = score_puzzle(easy, cfg_hs);
    CHECK(res_hs.solved && (res_hs.technique_mask & tech_bit(Tech::HIDDEN_SINGLE)));

    // Invalid grid: normal mode returns unscored payload, oracle mode throws
    std::array<uint8_t, 81> bad{};
    bad[0] = 5;
    bad[1] = 5;
#ifndef SCORER_DEBUG_ORACLE
    ScorerConfig cfg_norm{};
    const auto res_bad = score_puzzle(bad, cfg_norm);
    CHECK(res_bad.invalid && (res_bad.payload() == Payload{0, 0, 0, 0}));
#endif
    bool threw = false;
    try {
        (void)score_puzzle(bad, cfg);
    } catch (const InvalidPuzzleError&) {
        threw = true;
    }
    CHECK(threw);

    return 0;
}

Board make_single_digit_board(uint8_t d, std::initializer_list<uint8_t> cells) {
    Board b = make_board(dmask({8, 9}));
    for (uint8_t c : cells) {
        b.cands[c] |= BIT[d];
    }
    return b;
}

Board make_sdc_board(std::initializer_list<std::pair<uint8_t, uint16_t>> spec) {
    std::array<uint8_t, kCells> vals{};
    std::array<uint16_t, kCells> cms{};
    vals.fill(9);
    cms.fill(0);
    for (auto [c, m] : spec) {
        vals[c] = 0;
        cms[c] = m;
    }
    Board b{};
    Board::from_candidates(vals, cms, b);
    return b;
}

int test_tier4_chains() {
    auto ws = std::make_unique<Tier4Workspace>();
    Step s{};
    std::string detail;

    // 1. X-Chain Continuous Loop (4-node ring on d=5):
    //    r1c1 = r1c5 - r4c5 = r4c1 - r1c1 -> eliminates r7c1!=5 and r8c5!=5
    {
        auto b = make_single_digit_board(
            5, {rc(0, 0), rc(0, 4), rc(3, 4), rc(3, 0), rc(6, 0), rc(7, 4)});
        ws->reset_for_step();
        CHECK(find_x_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::X_CHAIN && s.tier == 4);
        CHECK(detail.find("Continuous Loop [len=4]") != std::string::npos);
        CHECK(s.eliminations.size() == 2);
        CHECK(has_elim(s, rc(6, 0), 5) && has_elim(s, rc(7, 4), 5));
    }

    // 2. X-Chain digit-major start_nodes tie-break:
    //    d=1 len=3 chain starting at r5c5 MUST beat d=2 len=3 chain starting at r1c1
    {
        auto b = make_board(dmask({8, 9}));
        // d=2 len=3 chain starting at r1c1: r1c1=r1c4 - r4c4=r4c2 -> elim r2c2!=2
        // Add neutral cells (r7c4, r8c2, r3c3) so ONLY r1 and r4 have strong links on d=2
        for (uint8_t c : {rc(0, 0), rc(0, 3), rc(3, 3), rc(3, 1), rc(1, 1),
                          rc(6, 3), rc(7, 1), rc(2, 2)}) {
            b.cands[c] |= BIT[2];
        }
        // d=1 len=3 chain starting at r5c5: r5c5=r5c8 - r8c8=r8c6 -> elim r6c6!=1 (b5 & c6)
        // Add neutral cells (r1c8, r2c6, r4c4) so ONLY r5 and r8 have strong links on d=1
        for (uint8_t c : {rc(4, 4), rc(4, 7), rc(7, 7), rc(7, 5), rc(5, 5),
                          rc(0, 7), rc(1, 5), rc(3, 3)}) {
            b.cands[c] |= BIT[1];
        }
        ws->reset_for_step();
        CHECK(find_x_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::X_CHAIN && s.eliminations.size() == 1);
        CHECK(detail.find("[len=3]") != std::string::npos);
        CHECK(has_elim(s, rc(5, 5), 1));
    }

    // 3. Grouped X-Chain len=3 (where plain X-Chain fails) + strong_adj dedup + CNL
    {
        auto b = make_single_digit_board(
            5,
            {rc(0, 0), rc(0, 4), rc(0, 5),
             rc(1, 3), rc(2, 3), rc(2, 5),
             rc(6, 3), rc(6, 0),
             rc(1, 0), rc(1, 1),
             rc(2, 1), rc(2, 8), rc(3, 1),
             rc(3, 4), rc(4, 4),
             rc(4, 5),
             rc(6, 8), rc(7, 8), rc(8, 8),
             rc(7, 1), rc(8, 1),
             rc(7, 4), rc(8, 5),
             rc(3, 2), rc(4, 2), rc(5, 2)});
        ws->reset_for_step();
        CHECK(!find_x_chain(b, *ws, 12, s, &detail));
        CHECK(find_grouped_x_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::X_CHAIN && s.tier == 4);
        CHECK(detail.find("Grouped X-Chain") != std::string::npos);
        CHECK(detail.find("[len=3]") != std::string::npos);
        CHECK(has_elim(s, rc(6, 0), 5));
    }

    // 3b. Grouped X-Chain strong_adj dedup when line & box coincide ({r1c1, r1c2})
    {
        auto b = make_single_digit_board(7, {rc(0, 0), rc(0, 1)});
        ws->reset_for_step();
        ensure_link_graph(b, *ws);
        build_grouped_digit_graph(b, 7, ws->graph.cand_cells_mask[7], ws->grouped);
        CHECK(ws->grouped.num_nodes == 3);
        CHECK(ws->grouped.strong_deg[0] == 1 && ws->grouped.strong_adj[0][0] == 1);
        CHECK(ws->grouped.strong_deg[1] == 1 && ws->grouped.strong_adj[1][0] == 0);
    }

    // 3c. Grouped X-Chain Continuous Loop (4-node grouped ring on d=5)
    {
        auto b = make_single_digit_board(
            5,
            {rc(0, 0), rc(0, 3), rc(0, 4),
             rc(1, 0), rc(1, 3), rc(1, 4),
             rc(2, 3),
             rc(2, 0), rc(6, 0),
             rc(6, 3), rc(7, 3),
             rc(6, 4), rc(7, 4),
             rc(2, 8),
             rc(6, 7), rc(6, 8),
             rc(7, 7), rc(7, 8),
             rc(4, 7),
             rc(7, 0), rc(7, 1)});
        ws->reset_for_step();
        CHECK(find_grouped_x_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::X_CHAIN);
        CHECK(detail.find("Grouped X-Chain Continuous Loop d=5 [len=4]") != std::string::npos);
        CHECK(has_elim(s, rc(2, 0), 5) && has_elim(s, rc(2, 3), 5) && has_elim(s, rc(6, 0), 5));
    }

    // 4. XY-Chain (non-bivalue target + negative + XY-Ring Continuous Loop)
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 3), dmask({2, 3})},
             {rc(3, 3), dmask({3, 4})},
             {rc(3, 1), dmask({4, 1})},
             {rc(1, 1), dmask({1, 5, 6, 7})}});
        ws->reset_for_step();
        CHECK(find_xy_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::XY_CHAIN && s.tier == 4);
        CHECK(detail.find("[len=7]") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(1, 1), 1));

        // Negative: break link between r1c4 and r4c4
        b.cands[rc(3, 3)] = dmask({5, 4});
        ws->reset_for_step();
        CHECK(!find_xy_chain(b, *ws, 12, s, &detail));
    }

    // 4b. XY-Chain Continuous Loop (8-node XY-Ring)
    {
        auto b = make_board(
            dmask({7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 4), dmask({2, 3})},
             {rc(3, 4), dmask({3, 4})},
             {rc(3, 0), dmask({4, 1})},
             {rc(0, 7), dmask({2, 7, 8, 9})},
             {rc(7, 4), dmask({3, 7, 8, 9})},
             {rc(3, 7), dmask({4, 7, 8, 9})},
             {rc(7, 0), dmask({1, 7, 8, 9})}});
        ws->reset_for_step();
        CHECK(find_xy_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::XY_CHAIN);
        CHECK(detail.find("Continuous Loop [len=8]") != std::string::npos);
        CHECK(s.eliminations.size() == 4);
        CHECK(has_elim(s, rc(0, 7), 2) && has_elim(s, rc(3, 7), 4) &&
              has_elim(s, rc(7, 0), 1) && has_elim(s, rc(7, 4), 3));
    }

    // 5. AIC Type 2 (same-cell reduction + cross-digit peer elimination) + Continuous Nice Loop
    {
        auto b = make_board(
            dmask({7, 8, 9}),
            {{rc(0, 0), dmask({1, 2, 5, 6})},
             {rc(0, 4), dmask({1, 2, 7, 8})},
             {rc(3, 4), dmask({2, 7, 8, 9})},
             {rc(3, 0), dmask({2, 7, 8, 9})}});
        ws->reset_for_step();
        CHECK(find_aic(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::AIC && s.tier == 4);
        CHECK(has_elim(s, rc(0, 0), 5) && has_elim(s, rc(0, 0), 6));
    }
    {
        auto b = make_board(
            dmask({7, 8, 9}),
            {{rc(0, 0), dmask({1, 8, 9})},
             {rc(0, 4), dmask({1, 2, 7})},
             {rc(3, 4), dmask({2, 8, 9})},
             {rc(3, 0), dmask({1, 2})},
             {rc(3, 7), dmask({2, 8, 9})},
             {rc(7, 0), dmask({1, 8, 9})}});
        ws->reset_for_step();
        CHECK(find_aic(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::AIC);
        CHECK(detail.find("Continuous Loop [len=6]") != std::string::npos);
        CHECK(s.eliminations.size() == 3);
        CHECK(has_elim(s, rc(0, 4), 7) && has_elim(s, rc(3, 7), 2) && has_elim(s, rc(7, 0), 1));
    }

    // 6. Synthetic non-simple repeated-node cycle rejection aligned with real Board bitmask geometry:
    //    n0=r1c1(1), n4=r4c1(1) share col c1 (so is_weak_link_geom(AIC, n0, n4) == true!),
    //    n5=r7c1(1) is their sole common peer on d=1, while n1=r5c5(2), n2=r5c8(2) have peer n6=r5c9(2).
    //    Intermediate nodes use distinct digits {2,3,4,5} with disjoint cells so no depth-1/3/5
    //    endpoints share any real-board elimination.
    //    Path [n0, n1, n2, n3, n7, n8, n1, n4] (depth 7) repeats n1 -> CNL upgrade MUST be rejected,
    //    falling back to open-chain [len=7] eliminating ONLY r7c1(1) (and NOT r5c9(2)).
    {
        const uint8_t c0 = rc(0, 0);  // r1c1 (d=1)
        const uint8_t c1 = rc(4, 4);  // r5c5 (d=2)
        const uint8_t c2 = rc(4, 7);  // r5c8 (d=2)
        const uint8_t c3 = rc(7, 7);  // r8c8 (d=3)
        const uint8_t c4 = rc(3, 0);  // r4c1 (d=1)
        const uint8_t c5 = rc(6, 0);  // r7c1 (d=1, open-chain target for n0 & n4)
        const uint8_t c6 = rc(4, 8);  // r5c9 (d=2, extra ring target on n1-n2; must NOT be emitted)
        const uint8_t c7 = rc(7, 1);  // r8c2 (d=4)
        const uint8_t c8 = rc(1, 1);  // r2c2 (d=5)

        auto b = make_board(dmask({8, 9}));
        b.cands[c0] |= BIT[1];
        b.cands[c4] |= BIT[1];
        b.cands[c5] |= BIT[1];
        b.cands[c1] |= BIT[2];
        b.cands[c2] |= BIT[2];
        b.cands[c6] |= BIT[2];
        b.cands[c3] |= BIT[3];
        b.cands[c7] |= BIT[4];
        b.cands[c8] |= BIT[5];

        ws->reset_for_step();
        ws->graph = LinkGraph{};
        ws->graph.cand_cells_mask[1].set(c0);
        ws->graph.cand_cells_mask[1].set(c4);
        ws->graph.cand_cells_mask[1].set(c5);
        ws->graph.cand_cells_mask[2].set(c1);
        ws->graph.cand_cells_mask[2].set(c2);
        ws->graph.cand_cells_mask[2].set(c6);
        ws->graph.cand_cells_mask[3].set(c3);
        ws->graph.cand_cells_mask[4].set(c7);
        ws->graph.cand_cells_mask[5].set(c8);

        const uint16_t n0 = static_cast<uint16_t>(c0 * 9 + 0);
        const uint16_t n1 = static_cast<uint16_t>(c1 * 9 + 1);
        const uint16_t n2 = static_cast<uint16_t>(c2 * 9 + 1);
        const uint16_t n3 = static_cast<uint16_t>(c3 * 9 + 2);
        const uint16_t n4 = static_cast<uint16_t>(c4 * 9 + 0);
        const uint16_t n5 = static_cast<uint16_t>(c5 * 9 + 0);
        const uint16_t n6 = static_cast<uint16_t>(c6 * 9 + 1);
        const uint16_t n7 = static_cast<uint16_t>(c7 * 9 + 3);
        const uint16_t n8 = static_cast<uint16_t>(c8 * 9 + 4);

        // Directed strong links matching Python test: n0=n1, n2=n3, n7=n8, n1=n4
        ws->graph.strong_all[n0][0] = n1; ws->graph.strong_all_deg[n0] = 1;
        ws->graph.strong_all[n2][0] = n3; ws->graph.strong_all_deg[n2] = 1;
        ws->graph.strong_all[n7][0] = n8; ws->graph.strong_all_deg[n7] = 1;
        ws->graph.strong_all[n1][0] = n4; ws->graph.strong_all_deg[n1] = 1;

        // BFS weak edges (omit n4-n0 so n1 cannot self-confirm at depth 3; is_weak_link_geom(n0, n4) is true!)
        auto add_weak = [&](uint16_t a, uint16_t bb) {
            ws->graph.weak_all[a][ws->graph.weak_all_deg[a]++] = bb;
            ws->graph.weak_all[bb][ws->graph.weak_all_deg[bb]++] = a;
        };
        add_weak(n1, n2);
        add_weak(n3, n7);
        add_weak(n8, n1);
        add_weak(n0, n5);
        add_weak(n4, n5);
        add_weak(n1, n6);
        add_weak(n2, n6);
        for (int u = 0; u < kChainNodes; ++u) {
            if (ws->graph.weak_all_deg[u] > 1) {
                std::sort(
                    ws->graph.weak_all[u].begin(),
                    ws->graph.weak_all[u].begin() + ws->graph.weak_all_deg[u]);
            }
        }
        ws->has_graph = true;

        CHECK(find_chain_on_graph(b, *ws, ChainMode::AIC, 8, s, &detail));
        CHECK(s.tech == Tech::AIC);
        CHECK(detail.find("Continuous Loop") == std::string::npos);
        CHECK(detail.find("[len=7]") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, c5, 1));
        CHECK(!has_elim(s, c6, 2));
    }

    return 0;
}

int test_tier4_als_and_sdc() {
    auto ws = std::make_unique<Tier4Workspace>();
    Step s{};
    std::string detail;

    // 1. ALS-XZ singly-linked + negative
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 4), dmask({1, 3})},
             {rc(1, 4), dmask({2, 3})},
             {rc(1, 0), dmask({2, 4, 5, 6})}});
        ws->reset_for_step();
        CHECK(find_als_xz(b, *ws, s, &detail));
        CHECK(s.tech == Tech::ALS_XZ && s.tier == 4);
        CHECK(detail.find("Singly-linked") != std::string::npos);
        CHECK(detail.find("RCC=1") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(1, 0), 2));

        // Break RCC by adding 1 to r2c5
        b.cands[rc(1, 4)] = dmask({1, 2, 3});
        ws->reset_for_step();
        CHECK(!find_als_xz(b, *ws, s, &detail));
    }

    // 2. ALS-XZ doubly-linked + cross-elimination into partner ALS
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 4})},
             {rc(0, 1), dmask({2, 4})},
             {rc(3, 0), dmask({1, 5})},
             {rc(3, 1), dmask({2, 5})},
             {rc(6, 0), dmask({1, 6, 7, 8})},
             {rc(0, 7), dmask({4, 6, 7, 8})},
             {rc(3, 7), dmask({5, 6, 7, 8})}});
        ws->reset_for_step();
        CHECK(find_als_xz(b, *ws, s, &detail));
        CHECK(s.tech == Tech::ALS_XZ);
        CHECK(detail.find("Doubly-linked") != std::string::npos);
        CHECK(detail.find("RCC={1,2}") != std::string::npos);
        CHECK(has_elim(s, rc(6, 0), 1) && has_elim(s, rc(0, 7), 4) && has_elim(s, rc(3, 7), 5));
    }
    {
        auto b = make_board(
            dmask({7, 8, 9}),
            {{rc(0, 0), dmask({1, 2, 4})},
             {rc(0, 1), dmask({1, 2, 4})},
             {rc(0, 3), dmask({1, 4, 5})},
             {rc(0, 4), dmask({1, 2, 5})},
             {rc(1, 3), dmask({4, 5, 6})},
             {rc(1, 4), dmask({4, 5, 6})}});
        ws->reset_for_step();
        CHECK(find_als_xz(b, *ws, s, &detail));
        CHECK(detail.find("Doubly-linked") != std::string::npos);
        CHECK(has_elim(s, rc(0, 3), 4));
    }

    // 3. Sue de Coq: classic, negative, extended, orphan digit, canonical size-1 tie-break
    {
        auto b_neg = make_sdc_board(
            {{rc(0, 0), dmask({1, 2, 3})},
             {rc(0, 1), dmask({2, 3, 4})},
             {rc(0, 4), dmask({1, 2})},
             {rc(1, 0), dmask({3, 4})}});
        CHECK(!find_sue_de_coq(b_neg, s, &detail));

        auto b_pos = make_sdc_board(
            {{rc(0, 0), dmask({1, 2, 3})},
             {rc(0, 1), dmask({2, 3, 4})},
             {rc(0, 4), dmask({1, 2})},
             {rc(1, 0), dmask({3, 4})},
             {rc(0, 7), dmask({1, 2, 7, 8})},
             {rc(2, 2), dmask({3, 4, 7, 8})}});
        CHECK(find_sue_de_coq(b_pos, s, &detail));
        CHECK(s.tech == Tech::SUE_DE_COQ && s.tier == 4);
        CHECK(s.eliminations.size() == 4);
        CHECK(has_elim(s, rc(0, 7), 1) && has_elim(s, rc(0, 7), 2) &&
              has_elim(s, rc(2, 2), 3) && has_elim(s, rc(2, 2), 4));

        // Extended SDC
        auto b_ext = make_sdc_board(
            {{rc(0, 0), dmask({1, 2, 3})},
             {rc(0, 1), dmask({2, 3, 4})},
             {rc(0, 3), dmask({1, 5})},
             {rc(0, 4), dmask({2, 5})},
             {rc(1, 0), dmask({3, 4})},
             {rc(0, 8), dmask({1, 5, 7, 8})},
             {rc(2, 1), dmask({4, 7, 8})}});
        CHECK(find_sue_de_coq(b_ext, s, &detail));
        CHECK(s.eliminations.size() == 3);
        CHECK(has_elim(s, rc(0, 8), 1) && has_elim(s, rc(0, 8), 5) && has_elim(s, rc(2, 1), 4));

        // Canonical size-1 L at later cell r1c7 beats size-2 extended L at r1c4,r1c5
        auto b_tb = make_sdc_board(
            {{rc(0, 0), dmask({1, 2, 3})},
             {rc(0, 1), dmask({2, 3, 4})},
             {rc(0, 3), dmask({1, 5})},
             {rc(0, 4), dmask({2, 5})},
             {rc(0, 6), dmask({1, 2})},
             {rc(1, 0), dmask({3, 4})},
             {rc(0, 8), dmask({1, 5, 7, 8})},
             {rc(2, 1), dmask({4, 7, 8})}});
        CHECK(find_sue_de_coq(b_tb, s, &detail));
        CHECK(detail.find("L=[r1c7]") != std::string::npos);

        // Orphan intersection digit elimination
        auto b_orp = make_sdc_board(
            {{rc(0, 0), dmask({1, 2, 5})},
             {rc(0, 1), dmask({2, 3, 5})},
             {rc(0, 2), dmask({3, 4, 5})},
             {rc(0, 4), dmask({1, 2})},
             {rc(1, 0), dmask({3, 4})},
             {rc(0, 8), dmask({5, 7, 8})},
             {rc(2, 1), dmask({5, 7, 8})}});
        CHECK(find_sue_de_coq(b_orp, s, &detail));
        CHECK(s.eliminations.size() == 2);
        CHECK(has_elim(s, rc(0, 8), 5) && has_elim(s, rc(2, 1), 5));
    }

    // 4. ALS-XY-Wing: external target, target inside pivot C, and negatives
    {
        auto b = make_board(
            dmask({4, 5, 6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 3})},
             {rc(0, 1), dmask({2, 3})},
             {rc(0, 4), dmask({1, 3})},
             {rc(3, 1), dmask({2, 3})},
             {rc(3, 4), dmask({3, 4, 5, 6, 7, 8})}});
        ws->reset_for_step();
        CHECK(find_als_xy_wing(b, *ws, s, &detail));
        CHECK(s.tech == Tech::ALS_XY_WING && s.tier == 4);
        CHECK(has_elim(s, rc(3, 4), 3));

        // Target inside pivot C
        auto b_piv = make_board(
            kAllCands,
            {{rc(0, 0), dmask({1, 3, 4})},
             {rc(0, 1), dmask({2, 3, 4})},
             {rc(0, 2), dmask({1, 2, 4})},
             {rc(0, 4), dmask({1, 3, 5})},
             {rc(0, 5), dmask({1, 3, 5})},
             {rc(1, 0), dmask({2, 3, 6})},
             {rc(1, 1), dmask({2, 3, 6})}});
        ws->reset_for_step();
        CHECK(find_als_xy_wing(b_piv, *ws, s, &detail));
        CHECK(s.tech == Tech::ALS_XY_WING);
        CHECK(has_elim(s, rc(0, 0), 3) && has_elim(s, rc(0, 1), 3));

        // Negative: same single RCC x == y == 1
        auto b_n1 = make_board(
            dmask({4, 5, 6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 4})},
             {rc(0, 4), dmask({1, 3})},
             {rc(3, 0), dmask({1, 3})},
             {rc(3, 4), dmask({3, 4, 5, 6, 7, 8})}});
        ws->reset_for_step();
        CHECK(!find_als_xy_wing(b_n1, *ws, s, &detail));

        // Negative: z equals the only RCC
        auto b_n2 = make_board(
            dmask({4, 5, 6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 4), dmask({1, 5})},
             {rc(3, 0), dmask({1, 2})},
             {rc(3, 4), dmask({1, 4, 5, 6, 7, 8})}});
        ws->reset_for_step();
        CHECK(!find_als_xy_wing(b_n2, *ws, s, &detail));
    }

    return 0;
}

int test_tier4_lazy_and_multithread() {
    auto ws = std::make_unique<Tier4Workspace>();
    Step s{};
    ScorerConfig cfg{};

    // Lazy workspace: XY-Chain hit MUST NOT build ALS list or RCC adj
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 3), dmask({2, 3})},
             {rc(3, 3), dmask({3, 4})},
             {rc(3, 1), dmask({4, 1})},
             {rc(1, 1), dmask({1, 5, 6, 7})}});
        CHECK(find_tier4(b, cfg, *ws, s, nullptr));
        CHECK(s.tech == Tech::XY_CHAIN);
        CHECK(ws->has_graph_built());
        CHECK(!ws->has_als_built());
        CHECK(!ws->has_rcc_built());
    }

    // Lazy workspace: ALS-XZ hit builds ALS list but MUST NOT build RCC adj
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 4), dmask({1, 3})},
             {rc(1, 4), dmask({2, 3})},
             {rc(1, 0), dmask({2, 4, 5, 6})}});
        ws->reset_for_step();
        CHECK(find_als_xz(b, *ws, s, nullptr));
        CHECK(ws->has_als_built());
        CHECK(!ws->has_rcc_built());
    }

    // Multi-threaded score_batch determinism (threads=1 vs threads=4)
    const std::array<std::string, 4> sample_strs = {
        "530070000600195000098000060800060003400803001700020006060000280000419005000080079",
        "050300409000007050400065021500000900097000130006000005960570003030400000705009040",
        "000000010400000000020000000000050407008000300001090000300400200050100000000806000",
        "000801000000000043500000000000070800000000100020030000600000075003400000000200600",
    };
    std::vector<std::array<uint8_t, kCells>> grids;
    for (int rep = 0; rep < 8; ++rep) {
        for (const auto& str : sample_strs) {
            grids.push_back(parse_grid_str(str));
        }
    }
    ScorerConfig oracle_cfg{};
    oracle_cfg.debug_verify_with_oracle = true;

    const auto b1 = score_batch(grids, oracle_cfg, 1);
    const auto b4 = score_batch(grids, oracle_cfg, 4);
    CHECK(b1.size() == grids.size() && b4.size() == grids.size());
    for (std::size_t i = 0; i < grids.size(); ++i) {
        CHECK(b1[i].result.base_tier == b4[i].result.base_tier);
        CHECK(b1[i].result.final_tier == b4[i].result.final_tier);
        CHECK(b1[i].result.stalls == b4[i].result.stalls);
        CHECK(b1[i].result.technique_mask == b4[i].result.technique_mask);
        CHECK(b1[i].result.fill_steps == b4[i].result.fill_steps);
        CHECK(b1[i].result.elim_steps == b4[i].result.elim_steps);
        CHECK(b1[i].result.cands_removed == b4[i].result.cands_removed);
    }

    // Worker exception propagation in oracle mode on invalid puzzle
    auto bad_grids = grids;
    bad_grids[17][0] = 5;
    bad_grids[17][1] = 5;
    bool caught = false;
    try {
        (void)score_batch(bad_grids, oracle_cfg, 4);
    } catch (const InvalidPuzzleError&) {
        caught = true;
    }
    CHECK(caught);

    return 0;
}

int test_audit_regressions() {
    auto ws = std::make_unique<Tier4Workspace>();
    Step s{};
    std::string detail;

    // 1. Empty Rectangle: same-stack single-cell row arm & same-band single-cell col arm
    {
        auto b1 = make_single_digit_board(
            1, {rc(0, 1), rc(1, 0), rc(2, 0), rc(3, 0), rc(3, 1), rc(6, 1)});
        CHECK(find_empty_rectangle(b1, s, &detail));
        CHECK(s.tech == Tech::EMPTY_RECTANGLE && s.eliminations.size() == 1);
        CHECK(has_elim(s, rc(6, 1), 1));

        // Negative: 2-cell row arm invalidates same-stack elimination
        b1.cands[rc(0, 2)] |= BIT[1];
        CHECK(!find_empty_rectangle(b1, s, &detail));

        auto b2 = make_single_digit_board(
            2, {rc(1, 0), rc(0, 1), rc(0, 2), rc(0, 3), rc(1, 3), rc(1, 6)});
        CHECK(find_empty_rectangle(b2, s, &detail));
        CHECK(s.tech == Tech::EMPTY_RECTANGLE && s.eliminations.size() == 1);
        CHECK(has_elim(s, rc(1, 6), 2));
    }

    // 2. WXYZ-Wing: Locked (Type-0) fires, single-unit Naked Quad remains excluded
    {
        auto b = make_board(
            dmask({6, 7, 8, 9}),
            {{rc(0, 0), dmask({1, 2, 3, 4})},
             {rc(0, 1), dmask({1, 2, 3, 4})},
             {rc(0, 4), dmask({1, 2})},
             {rc(1, 0), dmask({3, 4})},
             {rc(0, 7), dmask({1, 6, 7})},
             {rc(1, 1), dmask({3, 6, 7})}});
        CHECK(find_wxyz_wing(b, s, &detail));
        CHECK(s.tech == Tech::XYZ_WING && detail.find("Locked WXYZ-Wing") != std::string::npos);
        CHECK(s.eliminations.size() == 2);
        CHECK(has_elim(s, rc(0, 7), 1) && has_elim(s, rc(1, 1), 3));
    }

    // 3. Missing-candidate UR 1/2/4, Hidden UR, UL-6 + placed-digit soundness guard
    {
        auto b1 = make_board(
            dmask({4, 5, 6}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 1), dmask({1, 2})},
             {rc(3, 0), dmask({1, 2})},
             {rc(3, 1), dmask({1, 7})}});
        CHECK(find_unique_rectangle(b1, s, &detail));
        CHECK(detail.find("UR Type 1") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(3, 1), 1));

        // Soundness guard: placed digit 2 in box 3 blocks UR
        auto b1_blk = b1;
        b1_blk.values[rc(4, 2)] = 2;
        b1_blk.cands[rc(4, 2)] = 0;
        CHECK(!find_unique_rectangle(b1_blk, s, &detail));

        auto b2 = make_board(
            dmask({4, 5, 6}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 1), dmask({1, 2})},
             {rc(3, 0), dmask({1, 7})},
             {rc(3, 1), dmask({2, 7})},
             {rc(3, 5), dmask({4, 5, 7})}});
        CHECK(find_unique_rectangle(b2, s, &detail));
        CHECK(detail.find("UR Type 2") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(3, 5), 7));

        auto b4 = make_board(
            dmask({4, 5, 6}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 1), dmask({1, 2})},
             {rc(3, 0), dmask({1, 7})},
             {rc(3, 1), dmask({1, 2, 8})}});
        CHECK(find_unique_rectangle(b4, s, &detail));
        CHECK(detail.find("UR Type 4") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(3, 1), 2));

        auto bh = make_board(
            dmask({4, 5, 6}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 1), dmask({1, 8})},
             {rc(3, 0), dmask({1, 7})},
             {rc(3, 1), dmask({1, 2, 9})}});
        CHECK(find_unique_rectangle(bh, s, &detail));
        CHECK(detail.find("Hidden UR") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(3, 1), 2));

        auto b6 = make_board(
            dmask({4, 5, 6}),
            {{rc(0, 0), dmask({1, 2})},
             {rc(0, 3), dmask({1, 2})},
             {rc(1, 3), dmask({1, 2})},
             {rc(1, 6), dmask({1, 2})},
             {rc(2, 6), dmask({1, 2})},
             {rc(2, 0), dmask({1, 7})}});
        CHECK(find_unique_rectangle(b6, s, &detail));
        CHECK(detail.find("Unique Loop (6) Type 1") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, rc(2, 0), 1));
    }

    // 4. Grouped X-Chain: 5-cell ER cross in Box 0
    {
        auto b = make_single_digit_board(
            1,
            {rc(0, 0), rc(0, 1), rc(0, 2), rc(1, 0), rc(2, 0),
             rc(3, 0), rc(3, 4),
             rc(6, 4), rc(6, 8),
             rc(0, 8),
             rc(0, 5), rc(1, 3), rc(1, 5), rc(1, 6), rc(2, 3), rc(2, 5), rc(2, 7),
             rc(4, 0), rc(4, 1), rc(4, 3), rc(4, 4), rc(4, 6), rc(4, 8),
             rc(5, 1), rc(5, 2), rc(5, 3), rc(5, 5), rc(5, 7), rc(5, 8),
             rc(7, 1), rc(7, 2), rc(7, 3), rc(7, 4), rc(7, 5), rc(7, 6), rc(7, 7), rc(7, 8),
             rc(8, 0), rc(8, 2), rc(8, 3), rc(8, 4), rc(8, 5), rc(8, 6), rc(8, 7), rc(8, 8)});
        ws->reset_for_step();
        CHECK(!find_x_chain(b, *ws, 12, s, &detail));
        CHECK(find_grouped_x_chain(b, *ws, 12, s, &detail));
        CHECK(s.tech == Tech::X_CHAIN && detail.find("[len=5]") != std::string::npos);
        CHECK(has_elim(s, rc(0, 8), 1));
    }

    // 5. CNL revisit closure when t was visited at depth 1 (n0=n3 strong AND n0=n1-n2=n3-n0 ring)
    {
        const uint8_t c0 = rc(0, 0);
        const uint8_t c1 = rc(1, 0);
        const uint8_t c2 = rc(1, 4);
        const uint8_t c3 = rc(0, 4);
        const uint8_t c4 = rc(1, 7);
        auto b = make_board(dmask({8, 9}));
        for (uint8_t c : {c0, c1, c2, c3, c4}) b.cands[c] |= BIT[1];

        ws->reset_for_step();
        ws->graph = LinkGraph{};
        for (uint8_t c : {c0, c1, c2, c3, c4}) ws->graph.cand_cells_mask[1].set(c);

        const uint16_t n0 = static_cast<uint16_t>(c0 * 9 + 0);
        const uint16_t n1 = static_cast<uint16_t>(c1 * 9 + 0);
        const uint16_t n2 = static_cast<uint16_t>(c2 * 9 + 0);
        const uint16_t n3 = static_cast<uint16_t>(c3 * 9 + 0);
        const uint16_t n4 = static_cast<uint16_t>(c4 * 9 + 0);

        auto add_strong = [&](uint16_t a, uint16_t bb) {
            ws->graph.strong_all[a][ws->graph.strong_all_deg[a]++] = bb;
            ws->graph.strong_all[bb][ws->graph.strong_all_deg[bb]++] = a;
        };
        auto add_weak = [&](uint16_t a, uint16_t bb) {
            ws->graph.weak_all[a][ws->graph.weak_all_deg[a]++] = bb;
            ws->graph.weak_all[bb][ws->graph.weak_all_deg[bb]++] = a;
        };
        add_strong(n0, n1);
        add_strong(n0, n3);
        add_strong(n2, n3);
        add_weak(n1, n2);
        add_weak(n3, n0);
        add_weak(n1, n4);
        add_weak(n2, n4);
        for (int u = 0; u < kChainNodes; ++u) {
            if (ws->graph.strong_all_deg[u] > 1) {
                std::sort(
                    ws->graph.strong_all[u].begin(),
                    ws->graph.strong_all[u].begin() + ws->graph.strong_all_deg[u]);
            }
            if (ws->graph.weak_all_deg[u] > 1) {
                std::sort(
                    ws->graph.weak_all[u].begin(),
                    ws->graph.weak_all[u].begin() + ws->graph.weak_all_deg[u]);
            }
        }
        ws->has_graph = true;

        CHECK(find_chain_on_graph(b, *ws, ChainMode::AIC, 6, s, &detail));
        CHECK(detail.find("Continuous Loop [len=4]") != std::string::npos);
        CHECK(s.eliminations.size() == 1 && has_elim(s, c4, 1));
    }

    return 0;
}

int test_bug_plus_one() {
    // Genuine 17-clue puzzle reaching a textbook BUG+1 endgame at r7c4=9
    const auto grid = parse_grid_str(
        "000406000"
        "050000003"
        "000120000"
        "200000000"
        "004000000"
        "000095007"
        "000000200"
        "001300400"
        "070008000");

    // 1. End-to-end score_puzzle with allow_uniqueness=true vs false
    ScorerConfig cfg_on{};
    cfg_on.allow_uniqueness = true;
    cfg_on.debug_verify_with_oracle = true;
    cfg_on.record_trace = true;
    const ScoreResult res_on = score_puzzle(grid, cfg_on);
    CHECK(res_on.solved && !res_on.invalid);
    CHECK(res_on.base_tier == 3 && res_on.final_tier == 3);
    CHECK(res_on.stalls[2] == 6 && res_on.stalls[3] == 1 && res_on.stalls[4] == 0);
    CHECK(res_on.elim_steps == 7);
    CHECK((res_on.technique_mask & tech_bit(Tech::UNIQUE_RECTANGLE)) != 0);

    std::size_t bug_idx = res_on.trace.size();
    int bug_count = 0;
    for (std::size_t i = 0; i < res_on.trace.size(); ++i) {
        if (res_on.trace[i].detail.rfind("BUG+1", 0) == 0) {
            bug_idx = i;
            ++bug_count;
        }
    }
    CHECK(bug_count == 1);
    const uint8_t p = rc(6, 3);
    CHECK(res_on.trace[bug_idx].step.tech == Tech::UNIQUE_RECTANGLE);
    CHECK(res_on.trace[bug_idx].step.tier == 3);
    CHECK(res_on.trace[bug_idx].step.placements.size() == 1);
    CHECK(res_on.trace[bug_idx].step.placements[0].cell == p);
    CHECK(res_on.trace[bug_idx].step.placements[0].digit == 9);
    CHECK(res_on.trace[bug_idx].step.eliminations.empty());
    CHECK(res_on.trace[bug_idx].detail == "BUG+1 r7c4=9");

    ScorerConfig cfg_off{};
    cfg_off.allow_uniqueness = false;
    cfg_off.debug_verify_with_oracle = true;
    cfg_off.record_trace = true;
    const ScoreResult res_off = score_puzzle(grid, cfg_off);
    CHECK(res_off.solved && !res_off.invalid);
    CHECK(res_off.base_tier == 4 && res_off.final_tier == 4);
    CHECK((res_off.technique_mask & tech_bit(Tech::UNIQUE_RECTANGLE)) == 0);

    // 2. Replay up to the exact BUG+1 board state for direct positive & negative tests
    Board bug_board{};
    CHECK(Board::from_grid(grid, bug_board));
    for (std::size_t i = 0; i < bug_idx; ++i) {
        for (const auto& pl : res_on.trace[i].step.placements) {
            CHECK(bug_board.place(pl.cell, pl.digit));
        }
        for (const auto& el : res_on.trace[i].step.eliminations) {
            (void)bug_board.eliminate(el.cell, el.digit);
        }
    }

    Step s{};
    std::string detail;
    CHECK(find_bug_plus_one(bug_board, s, &detail));
    CHECK(s.tech == Tech::UNIQUE_RECTANGLE && s.tier == 3);
    CHECK(s.placements.size() == 1 && s.placements[0].cell == p && s.placements[0].digit == 9);
    CHECK(s.eliminations.empty());
    CHECK(detail == "BUG+1 r7c4=9");

    uint8_t other_biv = kCells;
    uint8_t biv_3row = kCells;
    for (uint8_t c = 0; c < kCells; ++c) {
        if (bug_board.values[c] != 0 || c == p) continue;
        if (other_biv == kCells) other_biv = c;
        if (biv_3row == kCells) {
            int row_empties = 0;
            for (uint8_t rc_cell : ROWS[ROW[c]]) {
                if (bug_board.values[rc_cell] == 0) ++row_empties;
            }
            if (row_empties >= 3) biv_3row = c;
        }
    }
    CHECK(other_biv < kCells && biv_3row < kCells);

    // Neg 1: Pure BUG (0 trivalue cells) -> false
    {
        Board b = bug_board;
        b.cands[p] &= static_cast<uint16_t>(kAllCands ^ BIT[9]);
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 2: BUG+2 (2 trivalue cells) -> false
    {
        Board b = bug_board;
        for (uint8_t d = 1; d <= 9; ++d) {
            if ((b.cands[other_biv] & BIT[d]) == 0) {
                b.cands[other_biv] |= BIT[d];
                break;
            }
        }
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 3: 4-candidate cell -> false
    {
        Board b = bug_board;
        for (uint8_t d = 1; d <= 9; ++d) {
            if ((b.cands[p] & BIT[d]) == 0) {
                b.cands[p] |= BIT[d];
                break;
            }
        }
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 4: Naked Single present -> false
    {
        Board b = bug_board;
        b.cands[other_biv] &= static_cast<uint16_t>(b.cands[other_biv] - 1);
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 5: Unit-count violation -> false
    {
        Board b = bug_board;
        uint16_t row_placed = 0;
        for (uint8_t c : ROWS[ROW[biv_3row]]) {
            if (b.values[c] != 0) row_placed |= BIT[b.values[c]];
        }
        const uint8_t drop_d = lsb_digit(b.cands[biv_3row]);
        uint8_t alt_d = 0;
        for (uint8_t d = 1; d <= 9; ++d) {
            if ((row_placed & BIT[d]) == 0 && (b.cands[biv_3row] & BIT[d]) == 0) {
                alt_d = d;
                break;
            }
        }
        CHECK(alt_d != 0);
        b.cands[biv_3row] = static_cast<uint16_t>((b.cands[biv_3row] ^ BIT[drop_d]) | BIT[alt_d]);
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 6: Placed-digit collision in trivalue cell p -> false
    {
        Board b = bug_board;
        uint8_t placed_d = 0;
        for (uint8_t c : ROWS[ROW[p]]) {
            if (b.values[c] != 0) {
                placed_d = b.values[c];
                break;
            }
        }
        CHECK(placed_d != 0);
        b.cands[p] = static_cast<uint16_t>((b.cands[p] ^ BIT[9]) | BIT[placed_d]);
        CHECK(!find_bug_plus_one(b, s, &detail));
    }
    // Neg 7: Duplicate placed digit guard -> false
    {
        Board b = bug_board;
        uint8_t first_filled = kCells;
        uint8_t second_filled = kCells;
        for (uint8_t c : ROWS[0]) {
            if (b.values[c] != 0) {
                if (first_filled == kCells) first_filled = c;
                else {
                    second_filled = c;
                    break;
                }
            }
        }
        CHECK(second_filled < kCells);
        b.values[second_filled] = b.values[first_filled];
        b.cands[second_filled] = BIT[b.values[first_filled]];
        CHECK(!find_bug_plus_one(b, s, &detail));
    }

    return 0;
}

}  // namespace

int main() {
    if (test_tier1() != 0) return 1;
    if (test_tier2() != 0) return 1;
    if (test_tier3_fish_and_chains() != 0) return 1;
    if (test_tier3_wings_and_quads() != 0) return 1;
    if (test_tier3_uniqueness() != 0) return 1;
    if (test_engine_guardrails_and_invalid() != 0) return 1;
    if (test_tier4_chains() != 0) return 1;
    if (test_tier4_als_and_sdc() != 0) return 1;
    if (test_tier4_lazy_and_multithread() != 0) return 1;
    if (test_audit_regressions() != 0) return 1;
    if (test_bug_plus_one() != 0) return 1;
    std::cout << "test_techniques: ALL PASS\n";
    return 0;
}

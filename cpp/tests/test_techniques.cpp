#include <algorithm>
#include <array>
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <string>
#include <vector>

#include "core/board.hpp"
#include "core/tables.hpp"
#include "scorer/engine.hpp"
#include "scorer/tier1.hpp"
#include "scorer/tier2.hpp"
#include "scorer/tier3.hpp"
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

}  // namespace

int main() {
    if (test_tier1() != 0) return 1;
    if (test_tier2() != 0) return 1;
    if (test_tier3_fish_and_chains() != 0) return 1;
    if (test_tier3_wings_and_quads() != 0) return 1;
    if (test_tier3_uniqueness() != 0) return 1;
    if (test_engine_guardrails_and_invalid() != 0) return 1;
    std::cout << "test_techniques: ALL PASS\n";
    return 0;
}

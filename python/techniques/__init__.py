"""Human-logic Sudoku technique detectors grouped by tier."""

from techniques.tier1 import (
    find_full_house,
    find_hidden_single,
    find_naked_single,
    tier1_detectors,
)
from techniques.tier2 import (
    TIER2_DETECTORS,
    find_box_line,
    find_hidden_subset,
    find_naked_subset,
    find_pointing,
)
from techniques.tier3 import (
    TIER3_DETECTORS,
    find_empty_rectangle,
    find_hidden_quad,
    find_naked_quad,
    find_skyscraper,
    find_swordfish,
    find_two_string_kite,
    find_unique_rectangle,
    find_w_wing,
    find_x_wing,
    find_xy_wing,
    find_xyz_wing,
    tier3_detectors,
)
from techniques.tier4 import TIER4_DETECTORS, build_aux_views

__all__ = [
    "find_full_house",
    "find_naked_single",
    "find_hidden_single",
    "tier1_detectors",
    "find_pointing",
    "find_box_line",
    "find_naked_subset",
    "find_hidden_subset",
    "TIER2_DETECTORS",
    "find_x_wing",
    "find_skyscraper",
    "find_two_string_kite",
    "find_empty_rectangle",
    "find_xy_wing",
    "find_w_wing",
    "find_xyz_wing",
    "find_swordfish",
    "find_unique_rectangle",
    "find_naked_quad",
    "find_hidden_quad",
    "TIER3_DETECTORS",
    "tier3_detectors",
    "TIER4_DETECTORS",
    "build_aux_views",
]

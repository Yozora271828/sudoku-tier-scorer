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
from techniques.tier3 import TIER3_DETECTORS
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
    "TIER3_DETECTORS",
    "TIER4_DETECTORS",
    "build_aux_views",
]

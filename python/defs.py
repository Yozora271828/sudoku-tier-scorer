"""Core types, technique bit definitions, config, and score result containers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from sdkb_io import Payload


class Tech(IntEnum):
    """Frozen 32-bit technique_mask bit indices (Design.md §4)."""

    # Tier 1: Direct Placements
    FULL_HOUSE = 0
    NAKED_SINGLE = 1
    HIDDEN_SINGLE = 2

    # Tier 2: Single-Unit Eliminations
    POINTING_PAIR_TRIPLE = 3
    BOX_LINE_REDUCTION = 4
    NAKED_PAIR = 5
    HIDDEN_PAIR = 6
    NAKED_TRIPLE = 7
    HIDDEN_TRIPLE = 8

    # Tier 3: Fixed Cross-Unit Patterns
    UNIQUE_RECTANGLE = 9  # BUG+1, UR Types 1-6, Hidden UR & 6-Cell Unique Loop
    NAKED_QUAD = 10
    HIDDEN_QUAD = 11
    SKYSCRAPER = 12
    X_WING = 13
    TWO_STRING_KITE = 14
    EMPTY_RECTANGLE = 15
    W_WING = 16
    XY_WING = 17
    SWORDFISH = 18
    XYZ_WING = 19  # XYZ / WXYZ-Wing
    FINNED_X_WING = 20  # Finned/Sashimi Fish (X-Wing & Swordfish)
    JELLYFISH = 21

    # Tier 4: Dynamic Chains & ALS
    X_CHAIN = 22  # Single-Digit X-Chains (Simple, Grouped & Continuous Loop)
    XY_CHAIN = 23  # XY-Chains & Continuous Loops
    AIC = 24  # General AIC & Continuous Nice Loops
    ALS_XZ = 25
    ALS_XY_WING = 26
    SUE_DE_COQ = 27

    # Tier 5: Cutoff
    TIER5_CUTOFF = 31


TECH_TIER: dict[Tech, int] = {
    Tech.FULL_HOUSE: 1,
    Tech.NAKED_SINGLE: 1,
    Tech.HIDDEN_SINGLE: 1,
    Tech.POINTING_PAIR_TRIPLE: 2,
    Tech.BOX_LINE_REDUCTION: 2,
    Tech.NAKED_PAIR: 2,
    Tech.HIDDEN_PAIR: 2,
    Tech.NAKED_TRIPLE: 2,
    Tech.HIDDEN_TRIPLE: 2,
    Tech.UNIQUE_RECTANGLE: 3,
    Tech.NAKED_QUAD: 3,
    Tech.HIDDEN_QUAD: 3,
    Tech.SKYSCRAPER: 3,
    Tech.X_WING: 3,
    Tech.TWO_STRING_KITE: 3,
    Tech.EMPTY_RECTANGLE: 3,
    Tech.W_WING: 3,
    Tech.XY_WING: 3,
    Tech.SWORDFISH: 3,
    Tech.XYZ_WING: 3,
    Tech.FINNED_X_WING: 3,
    Tech.JELLYFISH: 3,
    Tech.X_CHAIN: 4,
    Tech.XY_CHAIN: 4,
    Tech.AIC: 4,
    Tech.ALS_XZ: 4,
    Tech.ALS_XY_WING: 4,
    Tech.SUE_DE_COQ: 4,
    Tech.TIER5_CUTOFF: 5,
}


class OracleViolationError(AssertionError):
    """Raised when a detector proposes an invalid placement, false elimination, or no-op step."""


@dataclass(frozen=True, slots=True)
class Step:
    """Single logical solving step returned by a technique detector."""

    tech: Tech
    tier: int
    placements: tuple[tuple[int, int], ...] = ()
    eliminations: tuple[tuple[int, int], ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class ScorerConfig:
    """Configuration flags for the difficulty scorer (Design.md §5.3)."""

    allow_uniqueness: bool = True
    hidden_single_first: bool = False
    max_aic_depth: int = 12
    upgrade_thresh: tuple[int, int, int, int, int, int] = (0, 0, 8, 5, 9, 0)
    debug_verify_with_oracle: bool = False
    record_trace: bool = False


@dataclass(frozen=True)
class ScoreResult:
    """Complete scoring output for one puzzle."""

    final_tier: int
    base_tier: int
    stalls: tuple[int, int, int, int, int, int]
    technique_mask: int
    fill_steps: int
    elim_steps: int
    cands_removed: int
    solved: bool
    invalid: bool = False
    trace: tuple[Step, ...] | None = None

    @property
    def total_steps(self) -> int:
        return self.fill_steps + self.elim_steps

    def payload(self) -> Payload:
        """Return the 9-byte .sdkb MVP scorer payload tuple."""
        if self.invalid:
            return (0, 0, 0, 0)
        return (
            self.final_tier,
            self.base_tier,
            self.stalls[self.base_tier],
            self.technique_mask,
        )

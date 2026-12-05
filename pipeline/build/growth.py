"""Population growth from the resident registration series (December of each year), on today's borders.

Helper module (no build()): used by cities.py and states.py.

growth = population(end) / population(BASELINE_YEAR) - 1, over growth_years = [BASELINE_YEAR, end], where `end`
is the year the panels show (nation.json "year"). Every year is summed over the same 2026 si-gun-gu units and
provinces (build/stats.py), so a border change (Gunwi joining Daegu in 2023) is not counted as growth. A rate is
null (never a guess) when a year is missing or |growth| > MAX_GROWTH, a last sanity check.
"""

from __future__ import annotations

MAX_GROWTH = 0.5  # Korean new towns grow fast (Yangju +25% in 2021–2025)
BASELINE_YEAR = 2021  # a 4-year span ending at the year shown in panels


def rate(latest: float | None, earlier: float | None) -> float | None:
    """latest / earlier - 1, rounded; None if either is missing or |rate| > MAX_GROWTH."""
    if not latest or not earlier:
        return None
    g = latest / earlier - 1
    return round(g, 4) if abs(g) <= MAX_GROWTH else None


def growth(pop: dict[str, float | None], end_year: int) -> float | None:
    return rate(pop.get(str(end_year)), pop.get(str(BASELINE_YEAR)))

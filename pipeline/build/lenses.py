"""Lenses = per-hex map overlays built from si-gun-gu data (build/units.py) and land cover.

Each land hex is sampled at 7 points (see world.py). A si-gun-gu's population is spread over the hexes in proportion
to how many of all its sample points fall in each hex, so everyone is counted exactly once. Small gu that no sample
hits (Seoul's Jung-gu, several of Busan's) are added in full to the hex holding their centroid, or to the nearest
land hex if that centroid is on water. Density = people ÷ the hex's land area; every other si-gun-gu lens is the mean
of the units in the hex, weighted by those people.
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land

REQUIRES = ["_world", "_units"]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "land", "name": "Land"},
]


def nice(v: float, up: bool) -> float:
    """v rounded outward (up or down) to 2 significant digits."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    """[2nd, 98th] percentile of the non-null hex values, rounded outward; positive values only on a log scale."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    return [lo, hi] if hi > lo else [lo, nice(vals[-1], True)]


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."
INCHEON_NOTE = ("Incheon's four gu created in 2026 (Jemulpo, Yeongjong, Seohae, Geomdan) have no figure yet: "
                "this table still reports the old Jung-gu, Dong-gu and Seo-gu.")

# Lens id → metadata; the value is the _units field of the same id. counties.py reuses these.
UNIT_LENSES = {
    "growth": {
        "group": "people", "name": "Growth", "icon": "l-growth", "emoji": "📈", "unit": "population change, 2021–2025",
        "format": "pct", "scale": "linear", "higher_is": "neutral", "source": "kosis_population",
        "ramp": ["#8e1b1b", "#d0553f", "#f3b38f", "#f5f2ea", "#9cc9e0", "#3f8ac0", "#123f7a"],
        "domain": [-0.15, 0.15],
        "description": "Change in registered residents from December 2021 to December 2025, on today's borders. "
        "Colours are centred on no change and clamped at ±15%.",
        "note": INCHEON_NOTE,
    },
    "age": {
        "group": "people", "name": "Median age", "icon": "l-age", "emoji": "🎂", "unit": "years",
        "format": "years", "scale": "linear", "higher_is": "neutral", "source": "kosis_age",
        "ramp": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"],
        "description": "Median age of registered residents (November 2026), from single-year age counts.",
    },
    "ageing": {
        "group": "people", "name": "Aged 65+", "icon": "l-ageing", "emoji": "👴", "unit": "share of residents aged 65+",
        "format": "pct", "scale": "linear", "higher_is": "neutral", "source": "kosis_age",
        "ramp": ["#0d1b2a", "#274060", "#5b5f8a", "#a0638f", "#e07a6e", "#fbd3a5"],
        "description": "Share of registered residents aged 65 or older (November 2026). Above 20% is a "
        "'super-aged' society by the UN definition; South Korea as a whole passed it in 2024.",
    },
    "extinction": {
        "group": "people", "name": "Extinction risk", "icon": "l-extinction", "emoji": "🏚️",
        "unit": "women aged 20–39 ÷ residents aged 65+", "format": "float", "scale": "linear", "higher_is": "good",
        "source": "kosis_age",
        "ramp": ["#5c0a0a", "#a3261c", "#e0603a", "#f2b65c", "#cfe08a", "#6fbf7a", "#1f7a4d"],
        "domain": [0, 1.5],
        "description": "Regional extinction risk index (지방소멸위험지수, Lee Sang-ho, Korea Employment Information "
        "Service): women aged 20–39 ÷ residents aged 65+ (November 2026). Below 0.5 is 'at risk', below 0.2 'high "
        "risk' of the population not renewing itself. Colours are clamped at 1.5.",
        "note": "Below 0.5: at risk. Below 0.2: high risk.",
    },
    "tfr": {
        "group": "people", "name": "Fertility", "icon": "l-tfr", "emoji": "👶", "unit": "births per woman (TFR)",
        "format": "float", "scale": "linear", "higher_is": "neutral", "source": "kosis_births",
        "ramp": ["#2a0a2e", "#5b1f5e", "#8f3b80", "#c46a8f", "#ec9fa0", "#fde2c8"],
        "description": "Total fertility rate in 2025: the children a woman would have at that year's birth rates "
        "by age. 2.1 replaces a population; South Korea's was 0.75 in 2024, the world's lowest.",
        "note": INCHEON_NOTE,
    },
    "foreign_born": {
        "group": "people", "name": "Foreign residents", "icon": "l-foreign-born", "emoji": "🌍",
        "unit": "share of residents", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "source": "kosis_foreign",
        "ramp": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"],
        "description": "Foreign residents ÷ all residents (2024): foreign nationals living in Korea for over 90 "
        "days, naturalised citizens and their children (Ministry of the Interior and Safety).",
        "note": INCHEON_NOTE,
    },
    "income": {
        "group": "prosperity", "name": "Wages", "icon": "l-income", "emoji": "💵", "unit": "average pay per wage earner, ₩",
        "format": "krw", "scale": "linear", "higher_is": "good", "source": "kosis_wages",
        "ramp": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
        "description": "Average taxable pay of wage earners, by where they live (National Tax Service year-end "
        "settlement, 2023). Wages only: the self-employed and pensioners are not counted.",
        "note": INCHEON_NOTE,
    },
    "gdp_pc": {
        "group": "prosperity", "name": "GRDP per person", "icon": "l-gdp", "emoji": "🏭", "unit": "₩ per resident",
        "format": "krw", "scale": "log", "higher_is": "neutral", "source": "kosis_grdp",
        "ramp": ["#10162b", "#233a6b", "#3f6fa8", "#73a6cf", "#b9d9ea", "#f4fbff"],
        "description": "Gross regional domestic product (2023) ÷ registered residents. GRDP is counted where the "
        "work is done, so business districts and industrial towns are far above where their workers live.",
        "note": INCHEON_NOTE,
    },
    "unemployment": {
        "group": "prosperity", "name": "Unemployment", "icon": "l-unemployment", "emoji": "📉",
        "unit": "unemployed ÷ labour force", "format": "pct", "scale": "linear", "higher_is": "bad",
        "source": "kosis_labour",
        "ramp": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
        "description": "Unemployment rate in the second half of 2025 (Regional Employment Survey, residents aged "
        "15+). The survey rounds to thousands, so small counties can show 0%.",
        "note": INCHEON_NOTE,
    },
    "homeownership": {
        "group": "prosperity", "name": "Homeowners", "icon": "l-homeownership", "emoji": "🔑",
        "unit": "households living in a home they own", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "source": "kosis_census",
        "ramp": ["#1c1a05", "#45410f", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"],
        "description": "Households living in their own home ÷ all households (2025 census). Jeonse and monthly "
        "rent are the alternatives.",
        "note": INCHEON_NOTE,
    },
    "home_price": {
        "group": "prosperity", "name": "Home prices", "icon": "l-home", "emoji": "🏠",
        "unit": "change in the sale price index, Oct 2021 → Oct 2026", "format": "pct", "scale": "linear",
        "higher_is": "neutral", "source": "rone",
        "ramp": ["#7a1236", "#c2456a", "#efa7b3", "#f5f2ea", "#a9d3c0", "#4f9f86", "#13524a"],
        "domain": [-0.3, 0.3],
        "description": "Change in the Korea Real Estate Board's sale price index of all housing over five years, "
        "from just before the 2022 peak to October 2026. It shows where prices rose or fell, not what homes cost. "
        "Colours are centred on no change and clamped at ±30%.",
        "note": "The survey covers cities and a few counties: most rural gun, and Incheon's four gu created in 2026, "
        "have no index.",
    },
    "bachelors": {
        "group": "knowledge", "name": "Degrees", "icon": "l-degrees", "emoji": "🎓",
        "unit": "Koreans 25+ with a 4-year degree or higher", "format": "pct", "scale": "linear", "higher_is": "good",
        "source": "kosis_census",
        "ramp": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
        "description": "Korean nationals aged 25+ who graduated from a 4-year university or went on to graduate "
        "school ÷ all aged 25+ (2025 census). 2- and 3-year college graduates are not counted.",
        "note": INCHEON_NOTE,
    },
}

LAND_LENSES = {
    "forest": (
        ["forest"],
        {
            "name": "Forest", "icon": "l-forest", "emoji": "🌲",
            "ramp": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
            "description": "Share of the hex's land covered by trees (ESA WorldCover 2021).",
        },
    ),
    "farmland": (
        ["crop", "pasture"],
        {
            "name": "Farmland", "icon": "l-farmland", "emoji": "🌾",
            "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
            "description": "Share of the hex's land that is cropland, rice paddies included (ESA WorldCover 2021).",
        },
    ),
    "developed": (
        ["developed"],
        {
            "name": "Built-up", "icon": "l-developed", "emoji": "🏙️",
            "ramp": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
            "description": "Share of the hex's land that is built up (ESA WorldCover 2021).",
        },
    ),
}


def _round(v: float, fmt: str):
    if v is None:
        return None
    return round(v, 4) if fmt == "pct" else round(v, 2) if fmt == "float" else round(v, 1 if abs(v) < 1000 else 0)


def place_units(world: dict, units: dict) -> tuple[list[list[tuple[int, float]]], list[str]]:
    """Per cell, [(unit index, people)]: population spread by sample hits, unsampled units at their centroid's cell.
    Returns (parts, names of unsampled units moved onto land)."""
    grid = HexGrid(**world["grid"])
    owner, samples = world["owner"], world["county_samples"]
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    total_hits = Counter(k for s in samples for k in s if k >= 0)
    pop = [units.get(g, {}).get("population") for g in world["counties"]]

    small_by_cell: dict[int, list[int]] = {}
    moved = []
    for k, g in enumerate(world["counties"]):
        u = units.get(g)
        if total_hits[k] or not u or not pop[k] or u["x"] is None:
            continue
        cell = grid.cell_at(u["x"], u["y"])
        if cell < 0 or owner[cell] < 0:
            cell = nearest_land(grid, owner, max(cell, 0), u["x"], u["y"], state_index.get(u["state_fips"], -1))
            moved.append(u["name_en"] or g)
        small_by_cell.setdefault(cell, []).append(k)

    parts: list[list[tuple[int, float]]] = [[] for _ in range(grid.size)]
    for i, s in enumerate(samples):
        if not s:
            continue
        p = [(k, pop[k] * hits / total_hits[k]) for k, hits in Counter(x for x in s if x >= 0).items() if pop[k]]
        p += [(k, pop[k]) for k in small_by_cell.get(i, [])]
        parts[i] = p
    return parts, moved


def build() -> None:
    world = load_interim("_world")
    payload = load_interim_payload("_units")
    units, periods = payload["data"]["units"], payload["data"]["periods"]
    grid = HexGrid(**world["grid"])
    owner, samples = world["owner"], world["county_samples"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius**2
    rec = [units.get(g) for g in world["counties"]]

    parts, moved = place_units(world, units)
    people = [sum(p for _, p in ps) if ps else None for ps in parts]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        if people[i] is not None:
            land = sum(1 for x in s if x >= 0) or 1  # a hex whose samples all miss units still counts its centre
            density[i] = round(people[i] / (hex_area * land / len(s)), 2)
    total_units = sum(r["population"] for r in rec if r and r["population"])
    total_hexes = sum(p for p in people if p)
    print(f"    population on hexes {total_hexes:,.0f} of {total_units:,.0f} ({total_hexes / total_units:.4%})")
    if moved:
        print(f"    {len(moved)} unsampled units placed on the nearest land hex: {', '.join(moved)}")

    lenses = [{
        "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
        "unit": "people / km²", "format": "int", "scale": "log",
        "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], "higher_is": "neutral",
        "source": "kosis_age",
        "description": "Registered residents per km² of land (November 2026). Each si-gun-gu's population is spread "
        "over its hexes in proportion to how much of it each hex covers.",
        "values": density,
    }]
    for lid, meta in UNIT_LENSES.items():
        values = [None] * grid.size
        for i, ps in enumerate(parts):
            vals = [(rec[k][lid], p) for k, p in ps if rec[k][lid] is not None]
            wsum = sum(p for _, p in vals)
            if wsum:
                values[i] = _round(sum(v * p for v, p in vals) / wsum, meta["format"])
        lenses.append({"id": lid, **meta, "values": values})

    pct, cover = world["pct"], world.get("cover") or [1] * grid.size  # cover 0 = no land-cover samples: no data
    for lid, (keys, meta) in LAND_LENSES.items():
        values = [round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None
                  for i in range(grid.size)]
        lenses.append({"id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct",
                       "scale": "linear", "higher_is": "neutral", "source": "worldcover", "values": values})

    for lens in lenses:
        if "domain" in lens:  # fixed by the lens itself (a clamped scale)
            continue
        lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
        lens["description"] += DOMAIN_NOTE

    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    vintage = "KOSIS: " + "; ".join(periods[k] for k in ("age", "growth", "births", "foreign", "wages", "gdp", "labour", "census"))
    write_web("lenses.json", {"vintage": vintage, "groups": groups, "lenses": lenses})


def check(web_dir) -> list[tuple[str, str]]:
    """Korean lenses: clamped domains where the scale needs them, and value ranges (pipeline.check validates the shape)."""
    import json
    from pathlib import Path

    path = Path(web_dir) / "lenses.json"
    if not path.exists():
        return [("NOTE", "lenses.json missing (pipeline.check reports it)")]
    by_id = {l.get("id"): l for l in json.loads(path.read_text(encoding="utf-8")).get("lenses", []) if isinstance(l, dict)}
    out = []
    for lid, meta in UNIT_LENSES.items():
        lens = by_id.get(lid)
        if lens is None:
            out.append(("NOTE", f"lens {lid} not built"))
            continue
        if "domain" in meta and lens.get("domain") != meta["domain"]:
            out.append(("FAIL", f"lens {lid}: domain must be clamped to {meta['domain']}"))
        nums = sorted(v for v in lens.get("values") or [] if v is not None)
        if nums:
            out.append(("PASS", f"lens {lid}: {len(nums)} hexes, median {nums[len(nums) // 2]}, range {nums[0]}…{nums[-1]}"))
    return out

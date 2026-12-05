"""Cities = South Korea's metropolitan-level cities and every si (시), with KOSIS statistics.

* Seoul, Busan, Daegu, Incheon, Daejeon, Ulsan and Sejong are each a whole province.
* Gwangju is its five autonomous gu inside Jeonnam-Gwangju (the province formed by the 2026 merger); its id is
  29000, after its former province code.
* Every other city is one si-gun-gu unit whose name ends in 시, with the unit's code as id (41110 = Suwon).

Statistics come from build/stats.py (KOSIS, on 2026 borders); home value and rent from R-ONE (provinces and
Gwangju only, so other cities leave them null). A city's footprint is the land cells where at least
FOOTPRINT_MAJORITY of the 7 si-gun-gu samples are its units (a city smaller than that gets its best cell). Its
position (x, y) and banner cell are its most built-up footprint cell (ESA WorldCover "developed" share), since many
si stretch over farmland and mountains around one urban core; bigger cities choose first, and a city whose cells
are all taken moves to a free cell up to 2 rings away. `metro` is true for every city: the US "micropolitan" tier it
separates in usaciv has no Korean equivalent (every si is a city by law), and the frontend's rankings leave out
non-metro cities.
"""

from __future__ import annotations

import math

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .growth import BASELINE_YEAR, growth
from .stats import MOIS_MERGED, Units
from .units import province_housing
from .yields import INDUSTRIES, economy, yield_defs

REQUIRES = ["_world", "_stats", "korea_boundaries", "kosis_population", "rone"]
PRODUCES = ["cities.json", "nation.json"]

WHOLE_PROVINCE = ["11", "26", "27", "28", "30", "31", "36"]
GWANGJU = ("29000", "12", "Gwangju", "광주광역시")  # id, province, English and Korean name
CAPITAL = "11000"  # Seoul
FOOTPRINT_MAJORITY = 4  # of a cell's 7 si-gun-gu samples
PEERS = 5


def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    """Nearest land cell to (x, y), preferring `state`: the first ring with land, plus one more."""
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, state: int, max_rings=2):
    """Nearest untaken land cell within `max_rings`, preferring `state`; None if there is none."""
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


def footprint(world: dict, members: set[str]) -> set[int]:
    """Land cells where at least FOOTPRINT_MAJORITY of the 7 samples are `members`; else the cell with the most."""
    member_idx = {i for i, g in enumerate(world["counties"]) if g in members}
    votes = {}
    for cell, s in enumerate(world["county_samples"]):
        if s and world["owner"][cell] >= 0:
            n = sum(1 for k in s if k in member_idx)
            if n:
                votes[cell] = n
    cells = {c for c, n in votes.items() if n >= FOOTPRINT_MAJORITY}
    return cells or ({max(votes, key=votes.get)} if votes else set())


def add_ranks(cities: list[dict], yield_keys: list[str]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in ["population", "gdp", "gdp_per_capita", "growth", *yield_keys]:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]


def english_names(counties: list[dict]) -> tuple[dict, dict]:
    """KOSIS English names (C1_NM_ENG) of the map's units and provinces, matched like the statistics."""
    rows = load_interim("kosis_population")["rows"]
    units = Units(counties)
    unit_en, prov_en = {}, {}
    for code, r in rows.items():
        en = (r.get("name_en") or "").replace("_", "-")
        if len(code) == 2:
            prov_en[code] = en
        elif len(code) == 5:
            u = units.match(MOIS_MERGED.get(code[:2], code[:2]), r["name"])
            if u:
                unit_en.setdefault(u, en)
    return unit_en, prov_en


def build() -> None:
    world = load_interim("_world")
    stats_payload = load_interim_payload("_stats")
    stats = stats_payload["data"]
    bounds = load_interim("korea_boundaries")
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    developed = world["pct"]["developed"]
    year = stats["years"][-1]
    yields = yield_defs(stats)
    ykeys = [y["key"] for y in yields]

    prov = {s["fips"]: s for s in bounds["states"]}
    state_index = {fips: i for i, fips in enumerate(world["states"])}
    unit_en, prov_en = english_names(bounds["counties"])
    housing = province_housing(load_interim("rone"))  # R-ONE: provinces, Gwangju and the nation only

    # (id, province, English name, Korean name, member units)
    defs = [(f"{p}000", p, prov[p]["name"], prov[p]["name_ko"], [c["geoid"] for c in bounds["counties"] if c["state_fips"] == p])
            for p in WHOLE_PROVINCE]
    gid, gp, gen, gko = GWANGJU
    defs.append((gid, gp, gen, gko, [c["geoid"] for c in bounds["counties"] if c["state_fips"] == gp and c["name"].endswith("구")]))
    defs += [(c["geoid"], c["state_fips"], unit_en.get(c["geoid"]) or c["geoid"], c["name"], [c["geoid"]])
             for c in bounds["counties"] if c["state_fips"] not in WHOLE_PROVINCE and c["name"].endswith("시")]

    def record(p: str, members: list[str], whole: bool) -> dict:
        if whole:
            return stats["provinces"][p]
        recs = [stats["units"][u] for u in members]
        def total(get):
            vals = [get(r) for r in recs]
            return None if any(v is None for v in vals) else sum(vals)
        return {
            "pop": {y: total(lambda r, y=y: r["pop"][y]) for y in recs[0]["pop"]},
            **{k: total(lambda r, k=k: r[k]) for k in ("gdp", "labour", "employed", "unemployed", "agriculture", "jobs_total")},
            "jobs": {k: total(lambda r, k=k: r["jobs"][k]) for k in recs[0]["jobs"]},
        }

    cities = []
    for cid, p, en, ko, members in defs:
        rec = record(p, members, p in WHOLE_PROVINCE)
        econ = economy(rec, stats, yields)
        econ.update(housing.get(p if p in WHOLE_PROVINCE else cid, {}))
        econ["gdp_by_industry"] = stats["gdp_by_industry"].get(p if p in WHOLE_PROVINCE else cid)  # provinces, Gwangju
        cells = footprint(world, set(members))
        if not cells:
            raise ValueError(f"city {cid} {ko}: no land cell has one of its si-gun-gu")
        core = max(sorted(cells), key=lambda c: developed[c])
        x, y = grid.center(*grid.col_row(core))
        cities.append({
            "id": cid, "name": en, "name_en": en, "name_ko": ko,
            "full": en if p in WHOLE_PROVINCE or cid == gid else f"{en}, {prov[p]['name']}",
            "states": [prov[p]["abbr"]], "metro": True, "capital": cid == CAPITAL,
            "x": round(x, 1), "y": round(y, 1), "cell": core,
            **econ,
            "growth": growth(rec["pop"], year),
            "growth_years": [BASELINE_YEAR, year],
            "counties": sorted(members),
            "pop_series": {y: v for y, v in rec["pop"].items()},
            "_cells": cells,
        })
    cities.sort(key=lambda c: -c["population"])

    # Display names: "Suwon-si" → "Suwon", unless a bigger city already has that name (Gyeonggi's Gwangju-si).
    used = set()
    for c in cities:
        short = c["name"].removesuffix("-si")
        c["name"] = short if short not in used else c["name"]
        used.add(c["name"])

    # Banner cells: one city per cell, bigger cities first, preferring their most built-up free cell.
    taken: set[int] = set()
    moved = []
    for c in cities:
        free = [cell for cell in c["_cells"] if cell not in taken]
        if free:
            cell = max(sorted(free), key=lambda k: developed[k])
        else:
            state = state_index[next(s["fips"] for s in bounds["states"] if s["abbr"] == c["states"][0])]
            cell = free_cell(grid, owner, taken, c["cell"], c["x"], c["y"], state)
            if cell is None:
                cell = c["cell"]
            moved.append(c["name"])
        taken.add(cell)
        c["cell"] = cell
        c["footprint"] = sorted(c.pop("_cells") | {cell})
    add_ranks(cities, ykeys)

    print(f"    {len(cities)} cities; year {year}, GRDP {stats['gdp_year']}")
    for label, items in (
        ("with a one-hex footprint", [c["name"] for c in cities if len(c["footprint"]) == 1]),
        ("banner moved off their footprint (cells taken)", moved),
        *((f"without {k}", [c["name"] for c in cities if c["yields"][k] is None]) for k in ykeys),
        ("without growth", [c["name"] for c in cities if c["growth"] is None]),
    ):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")

    nation = economy(stats["nation"], stats, yields)
    nation.update(housing.get("00", {}))
    nation["gdp_by_industry"] = stats["gdp_by_industry"]["00"]
    nation["growth"] = growth(stats["nation"]["pop"], year)
    nation["growth_years"] = [BASELINE_YEAR, year]
    v = stats["vintages"]
    write_web("cities.json", cities)
    write_web(
        "nation.json",
        {
            "vintage": f"KOSIS: {v['population']}; {v['labour']}; {v['jobs']}",
            "year": year,
            "gdp_vintage": f"KOSIS: {v['gdp']}",
            "gdp_industries": stats["gdp_industries"],
            "nation": nation,
            "yields": yields,
            "industries": INDUSTRIES,
        },
    )

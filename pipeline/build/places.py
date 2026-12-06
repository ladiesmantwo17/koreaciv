"""Shared helpers for the map-layer builders (infrastructure, resources, wonders): put a point on the map and
match a statistics table's place names to Wikidata items.

`Locator.place(lon, lat)` → {x, y, cell, county, cbsa, state}: the South Korean land cell at the point, or the
nearest one within `rings` hexes (ports and coastal plants sit on water); `county` = the 5-digit si-gun-gu code at
that cell's centre, `cbsa` = the cities.json id whose `counties` hold it, `state` = province abbreviation. The
field names follow docs/DATA_CONTRACTS.md (inherited from the US version).

`match(name, items, suffixes, aliases)`: the Wikidata item whose Korean (or English) label, with a generic suffix
removed ("…원자력발전소", "…항", "…국립공원"), equals the table's name with the same suffixes removed. `aliases`
maps a table name to a label when they differ (renamed plants, ports Wikidata labels only in English).
"""

from __future__ import annotations

import json
import math
import re

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim


class Locator:
    def __init__(self, world: dict):
        self.world = world
        self.grid, self.proj = HexGrid(**world["grid"]), MapProjection(**world["projection"])
        self.owner, self.county, self.geoids = world["owner"], world["county"], world["counties"]
        abbr_of = {s["fips"]: s["abbr"] for s in load_interim("korea_boundaries")["states"]}
        self.abbrs = [abbr_of.get(f) for f in world["states"]]
        cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
        self.city_of = {g: c["id"] for c in cities for g in c.get("counties") or []}

    def land_cell(self, x: float, y: float, rings: int = 2) -> int:
        grid, owner = self.grid, self.owner
        cell = grid.cell_at(x, y)
        if cell < 0:
            return -1
        if owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            ring = list(dict.fromkeys(n for c in frontier for n in grid.neighbours(c) if n not in seen))
            seen.update(ring)
            land = [n for n in ring if owner[n] >= 0]
            if land:
                return min(land, key=lambda n: math.dist(grid.center(*grid.col_row(n)), (x, y)))
            frontier = ring
        return -1

    def place(self, lon: float, lat: float, rings: int = 2) -> dict | None:
        x, y = self.proj(lon, lat)
        cell = self.land_cell(x, y, rings)
        if cell < 0:
            return None
        ci = self.county[cell]
        geoid = self.geoids[ci] if ci >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "county": geoid,
                "cbsa": self.city_of.get(geoid) if geoid else None, "state": self.abbrs[self.owner[cell]]}


def stem(name: str | None, suffixes: tuple[str, ...] = ()) -> str:
    """A name without spaces, a bracketed note and the first matching suffix: '고현항 (거제시)' → '고현'."""
    s = re.sub(r"\s*\(.*?\)", "", name or "").replace(" ", "")
    for suf in suffixes:
        if suf and s.endswith(suf) and len(s) > len(suf):
            return s[: -len(suf)]
    return s


def match(name: str, items: list[dict], suffixes: tuple[str, ...], aliases: dict[str, str] | None = None) -> dict | None:
    """The item whose label stem equals the name's stem (aliases first); None when there is none or several."""
    if name in (aliases or {}):  # an alias names the label exactly
        hits = [it for it in items if aliases[name] in (it.get("ko"), it.get("en"))]
        return hits[0] if len({h["qid"] for h in hits}) == 1 else None
    want = name
    key = stem(want, suffixes)
    hits = [it for it in items if key and key in (stem(it.get("ko"), suffixes), stem(it.get("en"), suffixes),
                                                  it.get("ko"), it.get("en"))]
    return hits[0] if len({h["qid"] for h in hits}) == 1 else None

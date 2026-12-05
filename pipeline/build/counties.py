"""counties.json: one row per si-gun-gu (the map's "counties"), column-oriented, for the Explorer and the Advisors.

Values come from build/units.py and match the lenses (lenses.py UNIT_LENSES, same KOSIS tables and periods). Each
share is kept next to its count (ageing with pop_65, …) so the Advisors can sum provinces and cities exactly.
`cbsa` is the id of the cities.json city a unit belongs to: its province for Seoul, Busan, …, Sejong; 29000 for
Gwangju's five gu; the unit itself for a si; null for a gun (county).
"""

from __future__ import annotations

import json
from collections import Counter

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import GWANGJU, WHOLE_PROVINCE, nearest_land
from .lenses import DOMAIN_NOTE, UNIT_LENSES

REQUIRES = ["_world", "_units", "korea_boundaries", "cities.json"]
PRODUCES = ["counties.json"]

# Counts kept beside a lens share: (count key, label, unit, source, description).
COUNTS = {
    "ageing": ("pop_65", "Aged 65+", "residents", "kosis_age", "Registered residents aged 65 or older (November 2026)."),
    "foreign_born": ("foreign", "Foreign residents", "residents", "kosis_foreign",
                     "Foreign nationals, naturalised citizens and their children living in the si-gun-gu (2024)."),
    "homeownership": ("owners", "Owner households", "households", "kosis_census",
                      "Households living in a home they own (2025 census)."),
    "bachelors": ("graduates", "Graduates", "people aged 25+", "kosis_census",
                  "Korean nationals aged 25+ with a 4-year degree or higher (2025 census)."),
}
LAND = {  # output key → (world pct key, label, description)
    "forest": ("forest", "Forest", "Share of the si-gun-gu's land covered by trees (ESA WorldCover 2021)"),
    "crop": ("crop", "Cropland", "Share of the si-gun-gu's land that is cropland, rice paddies included (ESA WorldCover 2021)"),
    "developed": ("developed", "Built-up", "Share of the si-gun-gu's land that is built up (ESA WorldCover 2021)"),
}
LAND_NOTE = (", averaged over the hex samples that fall in it (each hex's share counted once per sample). "
             "Null for small gu that no sample hits.")


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is,
            "source": source, "description": description}


def fields() -> list[dict]:
    out = [
        _field("geoid", "Code", "text", None, "neutral", "korea_boundaries", "5-digit administrative code (2026)."),
        _field("name", "Si-gun-gu", "text", None, "neutral", "kosis_age", "English name (KOSIS romanisation)."),
        _field("name_ko", "Korean name", "text", None, "neutral", "korea_boundaries", "Korean name."),
        _field("state", "Province", "text", None, "neutral", "korea_boundaries", "Province abbreviation."),
        _field("population", "Population", "int", "people", "neutral", "kosis_age",
               "Registered residents (November 2026)."),
        _field("land_km2", "Land area", "km2", "km²", "neutral", "korea_boundaries",
               "Area of the si-gun-gu's administrative dong outlines on the equal-area map projection."),
        _field("density", "Density", "float", "people / km²", "neutral", "kosis_age", "Residents per km² of land."),
    ]
    for lid, meta in UNIT_LENSES.items():
        out.append(_field(lid, meta["name"], meta["format"], meta["unit"], meta["higher_is"], meta["source"],
                          meta["description"].replace(DOMAIN_NOTE, "")))
        if lid in COUNTS:
            key, label, unit, source, desc = COUNTS[lid]
            out.append(_field(key, label, "int", unit, "neutral", source, desc))
    for key, (_, label, desc) in LAND.items():
        out.append(_field(key, label, "pct", "share of land", "neutral", "worldcover", desc + LAND_NOTE))
    out.append(_field("cbsa", "City", "text", None, "neutral", "korea_boundaries",
                      "cities.json id of the city the si-gun-gu belongs to; null for a gun (county)."))
    out.append(_field("cell", "Map hex", "int", None, "neutral", "korea_boundaries",
                      "A representative land hex: the one nearest the si-gun-gu's centroid (in its own province "
                      "where possible). Lets a gu smaller than a hex still be found on the map."))
    return out


def city_of(unit: dict, city_ids: set[str]) -> str | None:
    p = unit["state_fips"]
    if p in WHOLE_PROVINCE:
        cid = f"{p}000"
    elif p == GWANGJU[1] and unit["name"].endswith("구"):
        cid = GWANGJU[0]
    else:
        cid = unit["geoid"]
    return cid if cid in city_ids else None


def build() -> None:
    world = load_interim("_world")
    units = load_interim_payload("_units")["data"]["units"]
    bounds = load_interim("korea_boundaries")
    abbr = {s["fips"]: s["abbr"] for s in bounds["states"]}
    by_geoid = {c["geoid"]: c for c in bounds["counties"]}
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))}
    grid, owner = HexGrid(**world["grid"]), world["owner"]
    state_idx = {fips: k for k, fips in enumerate(world["states"])}
    pct, cover = world["pct"], world.get("cover")

    # Land shares: sum each sample's hex share, per unit.
    land_sum = [Counter() for _ in world["counties"]]
    land_n = Counter()
    for cell, s in enumerate(world["county_samples"]):
        if not s or not (cover is None or cover[cell]) or owner[cell] < 0:
            continue
        for k in s:
            if k < 0:
                continue
            land_n[k] += 1
            for key, (pk, _, _) in LAND.items():
                land_sum[k][key] += pct[pk][cell]

    fs = fields()
    columns = [f["key"] for f in fs]
    rows = []
    for k, geoid in enumerate(world["counties"]):
        u = units[geoid]
        cell = None
        if u["x"] is not None:
            c = nearest_land(grid, owner, max(grid.cell_at(u["x"], u["y"]), 0), u["x"], u["y"], state_idx.get(u["state_fips"], -9))
            cell = c if c >= 0 else None
        row = {
            "geoid": geoid, "name": u["name_en"] or u["name_ko"], "name_ko": u["name_ko"], "state": abbr[u["state_fips"]],
            **{key: u[key] for key in ("population", "land_km2", "density")},
            **{lid: u[lid] for lid in UNIT_LENSES},
            **{COUNTS[lid][0]: u[COUNTS[lid][0]] for lid in COUNTS},
            **{key: (round(land_sum[k][key] / land_n[k] / 100, 4) if land_n[k] else None) for key in LAND},
            "cbsa": city_of(by_geoid[geoid], city_ids),
            "cell": cell,
        }
        rows.append([row[c] for c in columns])

    payload = load_interim_payload("_units")["data"]["periods"]
    vintage = f"KOSIS: {payload['age']}; {payload['census']}"
    write_web("counties.json", {"vintage": vintage, "fields": fs, "columns": columns, "rows": rows})
    in_city = sum(1 for r in rows if r[columns.index("cbsa")])
    print(f"    {len(rows)} si-gun-gu, {in_city} in a city, {sum(1 for k in range(len(rows)) if not land_n[k])} without land shares")

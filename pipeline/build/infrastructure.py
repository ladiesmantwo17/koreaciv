"""Tile improvements: expressways, major roads and railways rasterised onto hex links, plus ports and airports.

Lines are never shipped as polylines. Each Natural Earth 1:10m line is sampled every SAMPLE_KM along its length,
each sample is mapped to its hex, repeats in a row are dropped, a cell whose neighbours on the line already touch is
dropped (the line only clipped its corner; this keeps a road along a row boundary from zigzagging), and every step
between two cells becomes a link between neighbouring cells (a step that skips cells is filled with a hex line walk).
The browser draws a link as a road or rail segment from hex centre to hex centre.

Roads: class 0 = every road Natural Earth flags as an expressway (South Korea's expressways); class 1 = other roads at
scale rank <= MAJOR_MAX_SCALERANK. Rail: scale rank <= RAIL_MAX_SCALERANK, tier 0 "main line" at <=
RAIL_MAIN_SCALERANK. Links into North Korea, China or Japan (owner -2) are dropped.

Ports: trade ports ranked by the gross tonnage of ships entering and leaving in the year (KOSIS), placed by their
Wikidata point. Airports: every airport with traffic in the year (KOSIS), placed by Wikidata. A site's `cell` is the
land cell at its point, or the nearest one up to SITE_RINGS hexes away; x/y stay the true position.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .places import Locator, match

REQUIRES = ["_world", "natural_earth_roads", "natural_earth", "kosis_transport", "wikidata_places", "korea_boundaries",
            "cities.json"]
PRODUCES = ["infrastructure.json"]

SAMPLE_KM = 2.0  # half a 5 km hex's radius… keeps short links between neighbouring hexes
MAJOR_MAX_SCALERANK = 6
RAIL_MAX_SCALERANK = 8
RAIL_MAIN_SCALERANK = 6
SITE_RINGS = 2
PORT_MIN_GT = 30_000_000  # gross tonnage of ships in and out in the year
ROAD_CLASSES = [{"id": "expressway", "name": "Expressway"}, {"id": "major", "name": "Major road"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"}]
HUB_MIN = {"L": 10_000_000, "M": 1_000_000, "S": 0}  # passengers (arriving + departing) in the year
HUBS = {"L": "Large airport (10M+ passengers)", "M": "Medium airport (1M+ passengers)", "S": "Small airport"}
# Table names whose Wikidata label differs (matching only; coordinates always come from Wikidata).
PORT_ALIASES = {"포항": "Pohang", "동해·묵호": "Donghae Port", "진해": "Chinae", "속초": "Sokcho Port"}
AIRPORT_SUFFIXES = ("국제공항", "공항")
PORT_SUFFIXES = ("항", " Port", "Port", " Hang")

RULES = {
    "roads": "Natural Earth 1:10m roads in South Korea, sampled every 2 km and snapped to hex-centre links. Class 0: "
             "every road Natural Earth marks as an expressway. Class 1: other roads at Natural Earth scale rank "
             f"{MAJOR_MAX_SCALERANK} or less, where no expressway already joins the same two hexes. Natural Earth is "
             "map art, not a road register: newer expressways may be missing.",
    "rail": f"Natural Earth 1:10m railways at scale rank {RAIL_MAX_SCALERANK} or less, sampled every 2 km and snapped "
            f"to hex-centre links; tier 0 (main line) is scale rank {RAIL_MAIN_SCALERANK} or less. Natural Earth does "
            "not tell high-speed (KTX/SRT) lines from others.",
    "ports": f"Trade ports whose ships entering and leaving in the year add up to at least {PORT_MIN_GT / 1e6:.0f} "
             "million gross tons (Ministry of Oceans and Fisheries, via KOSIS): a measure of ship traffic, not of "
             "cargo. Placed at the port's Wikidata point.",
    "airports": "Every airport with scheduled traffic in the year (Korea Airports Corporation's national "
                "airport statistics, Incheon included, via KOSIS), placed at its Wikidata point. Size tiers by passengers "
                "(arriving and departing): large 10 million or more, medium 1 million or more, small the rest.",
}


# ------------------------------------------------------------------ hex helpers


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Cells on the hex line from a to b, both included (cube lerp with a tiny nudge to break ties)."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        c = _from_axial(grid, rx, rz)
        if c >= 0 and (not out or out[-1] != c):
            out.append(c)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]], keep=None) -> list[list[int]]:
    """Runs of distinct consecutive cells along a projected line, sampled every SAMPLE_KM. `keep(x, y)` False
    breaks the run (the sample is dropped)."""
    runs, run = [], []

    def add(x, y):
        nonlocal run
        if keep is not None and not keep(x, y):
            if len(run) > 1:
                runs.append(run)
            run = []
            return
        c = grid.cell_at(x, y)
        if c < 0:
            return
        if not run or run[-1] != c:
            run.append(c)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Drop detour cells: where the cells before and after a cell are neighbours themselves, the line only clipped
    that cell's corner. Without this, a road running along a row boundary zigzags between two rows."""
    out = []
    for c in run:
        while len(out) >= 2 and c in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != c:
            out.append(c)
    return out


def links_of(grid: HexGrid, run: list[int]) -> list[tuple[int, int]]:
    out = []
    run = straighten(grid, [c for path in ([run[0]], *(hex_walk(grid, a, b)[1:] for a, b in zip(run, run[1:])))
                            for c in path])
    for a, b in zip(run, run[1:]):
        path = hex_walk(grid, a, b)
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


# ------------------------------------------------------------------ roads and rail


def build_roads(grid, proj, owner, ne):
    cls_of = defaultdict(lambda: 9)
    for f in ne["roads"]:
        sr = f["scalerank"] if f["scalerank"] is not None else 99
        cls = 0 if f["expressway"] else 1 if sr <= MAJOR_MAX_SCALERANK else None
        if cls is None:
            continue
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts):
                for a, b in links_of(grid, run):
                    if (owner[a] < 0 and owner[b] < 0) or owner[a] == -2 or owner[b] == -2:
                        continue  # sea, or into North Korea / China / Japan
                    cls_of[(a, b)] = min(cls, cls_of[(a, b)])
    return [[a, b, cls, None] for (a, b), cls in sorted(cls_of.items())]


def build_rail(grid, proj, owner, ne, foreign_idx):
    tier_of = {}

    def keep(x, y):
        return foreign_idx.locate(x, y) < 0

    for f in ne["rail"]:
        sr = f["scalerank"] if f["scalerank"] is not None else 99
        if sr > RAIL_MAX_SCALERANK:
            continue
        tier = 0 if sr <= RAIL_MAIN_SCALERANK else 1
        for line in f["lines"]:
            pts = [proj(lon, lat) for lon, lat in line]
            for run in sample_cells(grid, pts, keep):
                for a, b in links_of(grid, run):
                    if owner[a] == -2 or owner[b] == -2 or (owner[a] < 0 and owner[b] < 0):
                        continue
                    tier_of[(a, b)] = min(tier, tier_of.get((a, b), 9))
    return [[a, b, t] for (a, b), t in sorted(tier_of.items())]


# ------------------------------------------------------------------ sites


def build_ports(loc: Locator, tr: dict, places: list[dict]) -> tuple[list[dict], list[str]]:
    out, missing = [], []
    for p in tr["ports"]:
        if p["gt"] < PORT_MIN_GT:
            continue
        hit = match(p["name_ko"], places, PORT_SUFFIXES, PORT_ALIASES)
        at = hit and loc.place(hit["lon"], hit["lat"], SITE_RINGS)
        if not at:
            missing.append(p["name_ko"])
            continue
        out.append({"id": hit["qid"], "name": _en(hit, p["name_ko"]), "name_ko": p["name_ko"], "rank": len(out) + 1,
                    "gt": p["gt"], "calls": p["calls"], "year": tr["year"], **at})
    return out, missing


def build_airports(loc: Locator, tr: dict, places: list[dict]) -> tuple[list[dict], list[str]]:
    out, missing = [], []
    civil = [p for p in places if p.get("ko") and p["ko"].endswith("공항")]  # not air bases (…공군기지, …비행장)
    for a in tr["airports"]:
        hit = match(a["name_ko"], civil, AIRPORT_SUFFIXES)
        at = hit and loc.place(hit["lon"], hit["lat"], SITE_RINGS)
        if not at:
            missing.append(a["name_ko"])
            continue
        hub = next(k for k, v in HUB_MIN.items() if a["passengers"] >= v)
        out.append({"id": hit.get("iata") or hit["qid"], "name": _en(hit, a["name_ko"]), "name_ko": a["name_ko"],
                    "hub": hub, "passengers": a["passengers"], "flights": a["flights"], "cargo_t": a["cargo_t"],
                    "year": tr["year"], **at})
    out.sort(key=lambda a: -a["passengers"])
    return out, missing


def _en(item: dict, fallback: str) -> str:
    return item.get("en") or item.get("ko") or fallback


# ------------------------------------------------------------------ build


def build() -> None:
    world = load_interim("_world")
    grid, proj, owner = HexGrid(**world["grid"]), MapProjection(**world["projection"]), world["owner"]
    ne = load_interim("natural_earth_roads")
    foreign = load_interim("natural_earth")["countries"]
    foreign_idx = ShapeIndex([Shape([[proj(lon, lat) for lon, lat in r] for r in c["rings"]]) for c in foreign],
                             cell_km=100)
    roads = build_roads(grid, proj, owner, ne)
    rail = build_rail(grid, proj, owner, ne, foreign_idx)

    loc = Locator(world)
    tr = load_interim_payload("kosis_transport")
    wd = load_interim_payload("wikidata_places")["data"]
    ports, no_port = build_ports(loc, tr["data"], wd["ports"])
    airports, no_air = build_airports(loc, tr["data"], wd["airports"])

    ne_vintage = load_interim_payload("natural_earth_roads")["vintage"]
    doc = {
        "version": 1,
        "vintage": {"roads": ne_vintage, "rail": ne_vintage, "ports": tr["vintage"], "airports": tr["vintage"],
                    "locations": "Wikidata"},
        "sources": ["natural_earth_roads", "kosis_transport", "wikidata_places"],
        "rules": RULES,
        "road_classes": ROAD_CLASSES,
        "rail_tiers": RAIL_TIERS,
        "hubs": HUBS,
        "roads": roads,
        "rail": rail,
        "ports": ports,
        "airports": airports,
        "unplaced": {"ports": no_port, "airports": no_air},
    }
    write_web("infrastructure.json", doc)
    road_cells = {c for a, b, *_ in roads for c in (a, b) if owner[c] >= 0}
    rail_cells = {c for a, b, _ in rail for c in (a, b) if owner[c] >= 0}
    land = sum(1 for o in owner if o >= 0)
    n0 = sum(1 for r in roads if r[2] == 0)
    print(f"    roads: {n0} expressway + {len(roads) - n0} major links on {len(road_cells)} of {land} land hexes; "
          f"rail: {len(rail)} links on {len(rail_cells)} hexes; {len(ports)} ports, {len(airports)} airports")
    if no_port or no_air:
        print(f"    ! no Wikidata point for ports {no_port}, airports {no_air}")


# ------------------------------------------------------------------ check


def _neighbours(grid_doc):
    return HexGrid(grid_doc["radius"], grid_doc["cols"], grid_doc["rows"])


def check(web_dir: Path) -> list[tuple[str, str]]:
    path = Path(web_dir) / "infrastructure.json"
    if not path.exists():
        return [("NOTE", "infrastructure.json not built (optional; run: build infrastructure --deps)")]
    out = []
    doc = json.loads(path.read_text(encoding="utf-8"))
    for k in ("version", "vintage", "sources", "road_classes", "roads", "rail", "ports", "airports"):
        if k not in doc:
            out.append(("FAIL", f"infrastructure.json lacks '{k}'"))
    if any(lv == "FAIL" for lv, _ in out):
        return out
    if doc["version"] != 1:
        out.append(("FAIL", f"infrastructure.json version {doc['version']!r} (expected 1)"))
    wpath = Path(web_dir) / "world.json"
    world = json.loads(wpath.read_text(encoding="utf-8")) if wpath.exists() else None
    if not world or "grid" not in world:
        return out + [("NOTE", "infrastructure.json: world.json unavailable, cell checks skipped")]
    grid = _neighbours(world["grid"])
    owner = world.get("owner") or []
    n = grid.size
    county_ids = {c["geoid"] for c in world.get("counties", [])}
    cpath = Path(web_dir) / "cities.json"
    city_ids = {c["id"] for c in json.loads(cpath.read_text(encoding="utf-8"))} if cpath.exists() else None
    spath = Path(web_dir) / "sources.json"
    if spath.exists():
        src = json.loads(spath.read_text(encoding="utf-8"))
        ids = {s["id"] for s in (src.get("sources", src) if isinstance(src, dict) else src) if isinstance(s, dict)}
        miss = [s for s in doc["sources"] if s not in ids]
        if ids and miss:
            out.append(("WARN", f"infrastructure.json cites sources missing from sources.json: {miss}"))

    def bad_link(link, ncls):
        if not isinstance(link, list) or len(link) < 3:
            return "shape"
        a, b, c = link[:3]
        if not all(isinstance(v, int) for v in (a, b, c)):
            return "types"
        if not (0 <= a < b < n):
            return "order/range"
        if b not in grid.neighbours(a):
            return "not neighbours"
        if len(owner) == n and owner[a] < 0 and owner[b] < 0:
            return "no land end"
        if not 0 <= c < ncls:
            return "class"
        return None

    for key, ncls in (("roads", len(doc["road_classes"])), ("rail", len(doc.get("rail_tiers") or [0, 1]))):
        links = doc[key]
        bad = [(l, why) for l in links if (why := bad_link(l, ncls))]
        pairs = [tuple(l[:2]) for l in links if isinstance(l, list)]
        dup = len(pairs) - len(set(pairs))
        if bad or dup:
            out.append(("FAIL", f"infrastructure.json {key}: {len(bad)} bad links (e.g. {bad[:2]}), {dup} duplicates"))
        else:
            cells = {c for l in links for c in l[:2]}
            out.append(("PASS", f"infrastructure.json {key}: {len(links)} neighbour links on {len(cells)} hexes"))
    if any(not (r[3] is None or isinstance(r[3], str)) for r in doc["roads"] if len(r) > 3):
        out.append(("FAIL", "infrastructure.json roads: route name must be a string or null"))

    def check_sites(key, num_keys):
        probs = []
        for s in doc[key]:
            c = s.get("cell")
            if not isinstance(c, int) or not 0 <= c < n or (len(owner) == n and owner[c] < 0):
                probs.append(f"{s.get('id')}: cell {c!r} is not land")
                continue
            if any(s.get(k) is not None and not isinstance(s.get(k), (int, float)) for k in num_keys):
                probs.append(f"{s.get('id')}: non-numeric value")
            cx, cy = grid.center(*grid.col_row(c))
            if not all(isinstance(s.get(k), (int, float)) for k in ("x", "y")) or \
                    math.dist((cx, cy), (s["x"], s["y"])) > (SITE_RINGS + 1) * world["grid"]["radius"] * 2:
                probs.append(f"{s.get('id')}: x/y far from its cell")
            if s.get("county") is not None and county_ids and s["county"] not in county_ids:
                probs.append(f"{s.get('id')}: unknown county {s['county']}")
            if s.get("cbsa") is not None and city_ids is not None and s["cbsa"] not in city_ids:
                probs.append(f"{s.get('id')}: unknown cbsa {s['cbsa']}")
        ids = [s.get("id") for s in doc[key]]
        if len(ids) != len(set(ids)):
            probs.append("duplicate ids")
        return probs

    for key, nums in (("ports", ("gt", "calls", "rank")), ("airports", ("passengers", "flights", "cargo_t"))):
        probs = check_sites(key, nums)
        if probs:
            out.append(("FAIL", f"infrastructure.json {key}: {len(probs)} problems, e.g. {probs[:3]}"))
        else:
            metro = sum(1 for s in doc[key] if s.get("cbsa"))
            out.append(("PASS", f"infrastructure.json {key}: {len(doc[key])} sites, {metro} in a mapped city"))
    hubs = Counter(a.get("hub") for a in doc["airports"])
    out.append(("NOTE", "infrastructure.json airports by hub: " + ", ".join(f"{k} {v}" for k, v in
                                                                         sorted(hubs.items(), key=lambda kv: str(kv[0])))))
    size = path.stat().st_size
    if size > 300_000:
        out.append(("WARN", f"infrastructure.json is {size / 1e3:.0f} kB (eager files should stay under ~300 kB)"))
    return out

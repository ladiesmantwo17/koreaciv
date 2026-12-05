"""gutiles.json: a tile map of the gu (and gun) of every city made of several si-gun-gu, one hex per unit.

Seoul's 25 gu cover about 9 of the main map's 5 km hexes, too few to tell them apart, so the City View draws them
as equal tiles in their real arrangement. Layout: the unit centroids (map km, from build/units.py) are scaled to a
pointy-top hex grid whose spacing is the cities' median nearest-neighbour distance; units are placed from the city
centre outwards, each on the free hex nearest its centroid; outlying gun are pulled in to just past the core. Axial coordinates (q, r), y pointing south as on the map.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim_payload, write_web

REQUIRES = ["_units", "cities.json"]
PRODUCES = ["gutiles.json"]

SQ3 = math.sqrt(3)
OUTLIER_HEXES = 0.8  # how far beyond the core an outlying unit may sit, in hexes
SPREAD = 1.7  # hex spacing ÷ median nearest-neighbour distance (smaller leaves holes inside the city)


def hex_xy(q: int, r: int, size: float = 1.0) -> tuple[float, float]:
    """Centre of the pointy-top hex (q, r) for a hex of circumradius `size`."""
    return size * SQ3 * (q + r / 2), size * 1.5 * r


def nearest_hex(x: float, y: float, size: float) -> tuple[int, int]:
    """The hex containing point (x, y) (cube rounding)."""
    q = (SQ3 / 3 * x - y / 3) / size
    r = (2 / 3 * y) / size
    s = -q - r
    rq, rr, rs = round(q), round(r), round(s)
    dq, dr, ds = abs(rq - q), abs(rr - r), abs(rs - s)
    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs
    return rq, rr


def layout(points: dict[str, tuple[float, float]]) -> dict[str, tuple[int, int]]:
    """{unit: (q, r)}: one distinct hex per unit, near its centroid."""
    if len(points) == 1:
        return {u: (0, 0) for u in points}
    pts = list(points.items())
    nn = sorted(min(math.dist(p, o) for v, o in pts if v != u) for u, p in pts)
    spacing = (nn[len(nn) // 2] or 1.0) * SPREAD  # centre-to-centre distance of neighbouring hexes
    size = spacing / SQ3
    # The median centre: one far island would drag a mean centre (and with it the core radius) towards itself.
    xs, ys = sorted(p[0] for _, p in pts), sorted(p[1] for _, p in pts)
    cx, cy = xs[len(xs) // 2], ys[len(ys) // 2]
    # Outlying gun (Ongjin's islands, Gunwi, Gijang) would leave long empty stretches: pull every unit farther than
    # the core (the 75th-percentile distance) in to at most OUTLIER_HEXES hexes beyond it, keeping its direction.
    dists = sorted(math.dist(p, (cx, cy)) for _, p in pts)
    core = dists[(len(dists) * 3) // 4]
    taken: dict[tuple[int, int], str] = {}
    out = {}
    for u, (x, y) in sorted(pts, key=lambda t: (math.dist(t[1], (cx, cy)), t[0])):
        lx, ly = x - cx, y - cy
        d = math.hypot(lx, ly)
        if d > core + OUTLIER_HEXES * spacing:
            k = (core + OUTLIER_HEXES * spacing) / d
            lx, ly = lx * k, ly * k
        q0, r0 = nearest_hex(lx, ly, size)
        best = None
        for ring in range(0, 12):
            for dq in range(-ring, ring + 1):
                for dr in range(-ring, ring + 1):
                    if max(abs(dq), abs(dr), abs(dq + dr)) != ring or (q0 + dq, r0 + dr) in taken:
                        continue
                    hx, hy = hex_xy(q0 + dq, r0 + dr, size)
                    d = math.dist((hx, hy), (lx, ly))
                    if best is None or d < best[0]:
                        best = (d, (q0 + dq, r0 + dr))
            if best:
                break
        taken[best[1]] = u
        out[u] = best[1]
    # Shift so the smallest q and r are 0 (simpler for the frontend).
    mq = min(q for q, _ in out.values())
    mr = min(r for _, r in out.values())
    return {u: (q - mq, r - mr) for u, (q, r) in out.items()}


def build() -> None:
    units = load_interim_payload("_units")["data"]["units"]
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    out = {}
    for c in cities:
        members = [u for u in c.get("counties") or [] if units.get(u, {}).get("x") is not None]
        if len(members) < 2:
            continue
        lay = layout({u: (units[u]["x"], units[u]["y"]) for u in members})
        out[c["id"]] = [{"geoid": u, "q": q, "r": r} for u, (q, r) in sorted(lay.items(), key=lambda t: (t[1][1], t[1][0]))]
    write_web("gutiles.json", {"version": 1, "orientation": "pointy", "cities": out})
    print(f"    {len(out)} cities: " + ", ".join(f"{c['name']} {len(out[c['id']])}" for c in cities if c["id"] in out))


def check(web_dir: Path) -> list[tuple[str, str]]:
    p = Path(web_dir) / "gutiles.json"
    if not p.exists():
        return [("NOTE", "gutiles.json: missing (optional, skipped)")]
    doc = json.loads(p.read_text(encoding="utf-8"))
    bad = []
    for cid, tiles in (doc.get("cities") or {}).items():
        cells = [(t["q"], t["r"]) for t in tiles]
        if len(set(cells)) != len(cells):
            bad.append(f"{cid}: two units share a tile")
        if len({t["geoid"] for t in tiles}) != len(tiles):
            bad.append(f"{cid}: a unit appears twice")
    if bad:
        return [("FAIL", f"gutiles.json: {m}") for m in bad]
    return [("PASS", f"gutiles.json: {len(doc.get('cities') or {})} cities with a tile map")]

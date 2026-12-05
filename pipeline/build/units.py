"""Per si-gun-gu measures for the lenses and the si-gun-gu table (an interim for lenses.py and counties.py).

Every KOSIS table is matched to the map's 2026 units like build/stats.py does (province crosswalk + name, see
Units), after leaf_rows() drops what is not a si-gun-gu row: national and province totals, Statistics Korea's
4-digit subtotals (1224 = Gwangju inside 12), the census's 동부/읍부/면부 subtotals, branch offices (출장소) and general
districts (일반구, whose city row already counts them, as 5-digit 41111 or 7-digit 3101011 codes).

Only the age table is on 2026 borders; in every other table Incheon's pre-2026 Jung-gu, Dong-gu and Seo-gu match no
unit, so Incheon's four new gu (제물포구, 영종구, 서해구, 검단구) have those measures null (never estimated).
Counts are kept next to each share (pop_65 with ageing, …) so provinces and cities can be summed exactly.
"""

from __future__ import annotations

import re

from ..core.geo import MapProjection
from ..core.store import load_interim, load_interim_payload, save_interim
from .growth import growth
from .stats import MOIS_MERGED, STATS_SIDO, Totals, Units

REQUIRES = ["_world", "_stats", "korea_boundaries", "kosis_age", "kosis_births", "kosis_wages", "kosis_foreign",
            "kosis_census", "rone"]
PRODUCES = ["_units"]

# National Tax Service province names (DT_133001N_4215 "A01" … "A17"; "A18" 기타 = abroad / unknown is skipped).
NTS_SIDO = {"서울": "11", "부산": "26", "대구": "27", "인천": "28", "광주": "12", "대전": "30", "울산": "31", "세종": "36",
            "경기": "41", "강원": "51", "충북": "43", "충남": "44", "전북": "52", "전남": "12", "경북": "47", "경남": "48",
            "제주": "50"}


def leaf_rows(rows: list[dict], system: str) -> list[tuple[dict, str]]:
    """(row, map province) for the si-gun-gu rows of a table in code `system` "mois", "stats" or "nts"."""
    names = {r["code"]: r["name"] for r in rows}
    out = []
    for r in rows:
        code, name = r["code"], r["name"]
        if "출장소" in name:
            continue
        childless = not any(c != code and c.startswith(code) for c in names)  # Sejong: a province with no rows below
        if system == "nts":
            p = names.get(code[:3])
            if p in NTS_SIDO and (len(code) == 5 or (len(code) == 3 and childless)):
                out.append((r, NTS_SIDO[p]))
            continue
        if len(code) == 2 and childless and name[:2] in NTS_SIDO:  # by name: tables number Sejong 29 or 27
            out.append((r, NTS_SIDO[name[:2]]))
            continue
        if len(code) not in (5, 7) or (system == "stats" and len(code) == 5 and code[2:] in ("003", "004", "005")):
            continue
        parent = code[:4] + "0" if len(code) == 5 else code[:5]
        if parent != code and re.sub(r"\(.*\)$", "", names.get(parent, "")).endswith("시"):
            continue  # a general district (일반구) inside its city
        prov = MOIS_MERGED.get(code[:2], code[:2]) if system == "mois" else STATS_SIDO.get(code[-5:-3])
        if prov:
            out.append((r, prov))
    return out


def rone_province(path: list[str]) -> str | None:
    """Map province of an R-ONE region path (its first name; "전남광주" is the merged province 12)."""
    return "12" if path[0] == "전남광주" else NTS_SIDO.get(path[0])


def province_housing(rone: dict) -> dict[str, dict]:
    """R-ONE median sale price and median monthly rent (₩) for "00" (the nation), each province, and "29000" (the
    city of Gwangju, an R-ONE sub-region of 전남광주). Other cities have no R-ONE figure."""
    out: dict[str, dict] = {}
    for table, field in (("median_price", "home_value"), ("median_rent", "median_rent")):
        for r in rone[table]:
            p = r["path"]
            code = ("00" if p == ["전국"] else "29000" if p == ["전남광주", "광주"]
                    else rone_province(p) if len(p) == 1 and p[0] not in ("전남", "광주") else None)
            if code and r["value"] is not None:
                out.setdefault(code, {})[field] = round(r["value"] * 1000)  # thousand won → won
    return out


def price_change(rone: dict, units: Units) -> dict[str, float]:
    """Change of the R-ONE sale price index of all housing per unit, from rone["index_from"] to rone["period"].
    A si split into general districts has its own row (the 일반구 rows under it are skipped)."""
    idx = {}
    for table in ("index_now", "index_then"):
        for r in rone[table]:
            p = r["path"]
            prov = rone_province(p)
            if not prov or (len(p) >= 2 and p[-2].endswith("시") and p[-1].endswith("구")):
                continue
            u = units.match(prov, p[-1]) if len(p) > 1 or prov == "36" else None
            if u and r["value"]:
                idx.setdefault(u, {})[table] = r["value"]
    return {u: round(v["index_now"] / v["index_then"] - 1, 4) for u, v in idx.items() if len(v) == 2}


def median_age(dist: list[float]) -> float | None:
    """Median of single-year counts (index = age, 100 = 100+), interpolated within the median year."""
    total = sum(dist)
    if not total:
        return None
    half, run = total / 2, 0.0
    for age, n in enumerate(dist):
        if n and run + n >= half:
            return round(age + (half - run) / n, 1)
        run += n
    return None


def ring_area_centroid(ring: list[tuple[float, float]]) -> tuple[float, float, float]:
    """(signed area, centroid x, centroid y) of a closed or open polygon ring (shoelace)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a /= 2
    return (a, cx / (6 * a), cy / (6 * a)) if a else (0.0, ring[0][0], ring[0][1])


def ratio(num, den, digits=4):
    return round(num / den, digits) if num is not None and den else None


def build() -> None:
    world = load_interim("_world")
    stats = load_interim("_stats")
    bounds = load_interim("korea_boundaries")
    units = Units(bounds["counties"])
    proj = MapProjection(**world["projection"])
    n_units = len(bounds["counties"])
    periods = {}

    # Land area and centroid (map km; Albers is equal-area) from the dong outlines.
    area, mx, my = {}, {}, {}
    for d in bounds["dongs"]:
        u = d["unit"]
        for ring in d["rings"]:
            a, cx, cy = ring_area_centroid([proj(lon, lat) for lon, lat in ring])
            a = abs(a)  # outlines are outer rings; their winding varies
            area[u] = area.get(u, 0) + a
            mx[u] = mx.get(u, 0) + cx * a
            my[u] = my.get(u, 0) + cy * a
    print(f"    land area {sum(area.values()):,.0f} km² over {len(area)} units")

    # Age: single-year distributions summed per unit (all residents and women).
    age_payload = load_interim_payload("kosis_age")
    periods["age"] = age_payload["vintage"]
    dist_all, dist_women, name_en, unmatched = {}, {}, {}, []
    for r, prov in leaf_rows(age_payload["data"]["rows"], "mois"):
        u = units.match(prov, r["name"])
        if not u:
            unmatched.append(f"{prov} {r['name']}")
            continue
        en = (r.get("name_en") or "").replace("_", "-")
        name_en.setdefault(u, en[:1].upper() + en[1:])  # KOSIS spells Sejong "sejong-si"
        for key, store in (("all", dist_all), ("women", dist_women)):
            cur = store.setdefault(u, [0] * 101)
            store[u] = [a + b for a, b in zip(cur, r[key])]
    print(f"    age: {len(dist_all)}/{n_units} units" + (f"; unmatched {', '.join(unmatched)}" if unmatched else ""))

    def collect(source: str, system: str, keys: list[str]) -> dict[str, Totals]:
        payload = load_interim_payload(source)
        periods[source.removeprefix("kosis_")] = payload["vintage"]
        totals = {k: Totals(f"{source} {k}") for k in keys}
        for r, prov in leaf_rows(payload["data"]["rows"], system):
            for k, t in totals.items():
                t.add(units, prov, r["name"], r.get(k))
        first = next(iter(totals.values()))
        first.report(n_units)
        return totals

    births = collect("kosis_births", "stats", ["births"])["births"]
    tfr_rows = {}
    for r, prov in leaf_rows(load_interim("kosis_births")["rows"], "stats"):
        u = units.match(prov, r["name"])
        if u and r.get("tfr") is not None:
            tfr_rows.setdefault(u, []).append(r["tfr"])
    wages = collect("kosis_wages", "nts", ["earners", "pay"])
    foreign = collect("kosis_foreign", "stats", ["foreign", "total"])
    census = collect("kosis_census", "stats", ["households", "owners", "adults", "graduates"])
    rone = load_interim_payload("rone")
    periods["prices"] = f"housing sale price index {rone['data']['index_from'][:4]}-{rone['data']['index_from'][4:]} → "                         f"{rone['data']['period'][:4]}-{rone['data']['period'][4:]}"
    prices = price_change(rone["data"], units)
    print(f"    rone price index: {len(prices)}/{n_units} units")
    if units.moved:
        print(f"    matched in another province (border changes): {', '.join(sorted(units.moved))}")

    out = {}
    for c in bounds["counties"]:
        u = c["geoid"]
        da, dw = dist_all.get(u), dist_women.get(u)
        pop = sum(da) if da else None
        pop65 = sum(da[65:]) if da else None
        w2039 = sum(dw[20:40]) if dw else None
        st = stats["units"][u]
        g = lambda t: None if (v := t.units.get(u)) is None else round(v)  # noqa: E731
        hh, own, adults, grads = (g(census[k]) for k in ("households", "owners", "adults", "graduates"))
        earners, pay = g(wages["earners"]), g(wages["pay"])
        fgn, ftot = g(foreign["foreign"]), g(foreign["total"])
        land = area.get(u)
        out[u] = {
            "name_ko": c["name"], "name_en": name_en.get(u) or None, "state_fips": c["state_fips"],
            "x": round(mx[u] / land, 1) if land else None, "y": round(my[u] / land, 1) if land else None,
            "land_km2": round(land, 1) if land else None,
            "population": pop, "density": ratio(pop, land, 1),
            "pop_65": pop65, "ageing": ratio(pop65, pop), "age": median_age(da) if da else None,
            "age_dist": da,  # single-year counts 0…100+ (for the City View citizens)
            "women_20_39": w2039, "extinction": ratio(w2039, pop65, 3),
            "births": g(births), "tfr": tfr_rows[u][0] if len(tfr_rows.get(u, [])) == 1 else None,
            "earners": earners, "income": round(pay / earners) if pay is not None and earners else None,
            "foreign": fgn, "foreign_born": ratio(fgn, ftot),
            "households": hh, "owners": own, "homeownership": ratio(own, hh),
            "adults_25": adults, "graduates": grads, "bachelors": ratio(grads, adults),
            "growth": growth(st["pop"], stats["years"][-1]),
            "gdp_pc": round(st["gdp"] / st["pop"][str(stats["gdp_year"])]) if st["gdp"] and st["pop"].get(str(stats["gdp_year"])) else None,
            "unemployment": ratio(st["unemployed"], st["labour"]),
            "employed": st["employed"],
            "home_price": prices.get(u),
        }
    nulls = {k: sum(1 for r in out.values() if r[k] is None) for k in next(iter(out.values())) if k not in ("name_en", "age_dist")}
    print(f"    null per field: { {k: v for k, v in nulls.items() if v} }")
    periods.update({"gdp": f"GRDP {stats['gdp_year']}", "labour": stats["labour_period"],
                    "growth": f"resident registration December {stats['years'][-1] - 4}–{stats['years'][-1]}"})
    save_interim("_units", {"periods": periods, "units": out})


"""Citizens: each city's mix of people for the City View's person icons, from KOSIS (kosis_citizens, _units).

Five rows per city: employed residents by occupation (Regional Employment Survey, the survey's six major groups),
residents by age (resident registration, single years, on 2026 borders), commuters by means of transport, Korean
adults 25+ by education and households by type (all three from the 2025 census).

A city adds up its si-gun-gu. The cities that are a whole province (Seoul, Busan, …, Sejong) take the province's
sum of every table row, so Incheon's pre-2026 gu (in the census and survey tables) still count; Gwangju and every si
add up their units, and a row is null when one of them is missing (never zeros). In the census tables '-' is 0;
cells withheld for confidentiality ('X', small counts) count as 0 and the row says how many (`withheld`).

Icon counts (`figures`) are computed here with largest-remainder rounding, so each row's figures add up exactly to
its icon count and the frontend only draws them.

`specialists` lists the categories whose share is at least SPECIALIST_HIGH or at most SPECIALIST_LOW times the
national share (up to MAX_HIGH over-represented, strongest first, then up to MAX_LOW under-represented; categories
under MIN_SHARE in both the city and the nation are skipped as noise).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import GWANGJU, WHOLE_PROVINCE
from .stats import STATS_SIDO, Totals, Units
from .units import leaf_rows, median_age

REQUIRES = ["kosis_citizens", "_units", "korea_boundaries", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "commute": 10}
SPECIALIST_HIGH = 1.5
SPECIALIST_LOW = 0.67
MIN_SHARE = 0.01
MAX_HIGH, MAX_LOW = 4, 2  # specialists kept: the strongest over- and under-represented categories


def _g(key, label, icon, plus, minus=(), lines=""):
    """A category: the sum of the `plus` fields minus the `minus` fields; `lines` names them in the KOSIS table."""
    return {"key": key, "label": label, "icon": icon, "lines": lines, "_plus": list(plus), "_minus": list(minus)}


C = lambda *items: [f"commute_{i}" for i in items]  # noqa: E731
E = lambda *items: [f"edu_{i}" for i in items]  # noqa: E731
H = lambda *items: [f"hh_{i}" for i in items]  # noqa: E731
OCC = "DT_1ES3A31S"
GROUPS = {
    "workforce": [
        _g("executive", "Managers & professionals", "c-executive", ["executive"], lines=f"{OCC} 05"),
        _g("clerk", "Office workers", "c-clerk", ["clerk"], lines=f"{OCC} 30"),
        _g("service", "Service & sales workers", "c-service", ["service"], lines=f"{OCC} 35"),
        _g("farmer", "Farmers, fishers & foresters", "c-farmer", ["farmer"], lines=f"{OCC} 60"),
        _g("maker", "Craft, machine & assembly workers", "c-maker", ["maker"], lines=f"{OCC} 65"),
        _g("builder", "Labourers, cleaners & guards", "c-builder", ["builder"], lines=f"{OCC} 90"),
    ],
    "age": [
        _g("child", "Children (under 18)", "c-child", [], lines="DT_1B04006 ages 0–17"),
        _g("young", "Young adults (18-34)", "c-young", [], lines="DT_1B04006 ages 18–34"),
        _g("midlife", "Middle-aged (35-64)", "c-midlife", [], lines="DT_1B04006 ages 35–64"),
        _g("elder", "Elders (65+)", "c-elder", [], lines="DT_1B04006 ages 65+"),
    ],
    "commute": [
        _g("car", "Car, van or truck", "c-car", C("T103", "T104"), lines="DT_1PA2503 T103 + T104"),
        _g("bus", "Bus or shuttle", "c-transit", C("T105", "T106", "T107"), lines="DT_1PA2503 T105 + T106 + T107"),
        _g("rail", "Subway or train", "c-rail", C("T108", "T109"), lines="DT_1PA2503 T108 + T109"),
        _g("multi", "Several modes (e.g. bus + subway)", "c-multi", C("T300"), lines="DT_1PA2503 T300"),
        _g("walk", "Walk", "c-walk", C("T101"), lines="DT_1PA2503 T101"),
        _g("other", "Bike, scooter, taxi & other", "c-bike", C("T102", "T110", "T111", "T120"),
           lines="DT_1PA2503 T102 + T110 + T111 + T120"),
    ],
    "education": [
        _g("less_than_hs", "Middle school or less", "c-edu0", E("T90", "T20", "T30"), lines="DT_1PM2501 T90 + T20 + T30"),
        _g("high_school", "High school", "c-edu1", E("T40"), lines="DT_1PM2501 T40"),
        _g("some_college", "Junior college, or university without a degree", "c-edu2", E("T50", "T60"), E("T61"),
           lines="DT_1PM2501 T50 + T60 − T61"),
        _g("bachelors", "University degree", "c-edu3", E("T61"), lines="DT_1PM2501 T61"),
        _g("graduate", "Graduate school", "c-edu4", E("T70", "T80"), lines="DT_1PM2501 T70 + T80"),
    ],
    "households": [
        _g("one_person", "One person", "c-hh1", H("T6010"), lines="DT_1JC1515 T6010"),
        _g("couple", "Couple only", "c-hh2", H("T2021"), lines="DT_1JC1515 T2021"),
        _g("family", "Couple with children", "c-hh3", H("T3021"), lines="DT_1JC1515 T3021"),
        _g("single_parent", "Single parent with children", "c-hh4", H("T3031", "T3041"), lines="DT_1JC1515 T3031 + T3041"),
        _g("multigen", "Three generations or more", "c-hh5", H("T4011", "T5010"), lines="DT_1JC1515 T4011 + T5010"),
        _g("other_household", "Other (siblings, grandparents with grandchildren, unrelated people…)", "c-hh6",
           H("T1010"), H("T6010", "T2021", "T3021", "T3031", "T3041", "T4011", "T5010"),
           lines="DT_1JC1515 T1010 − the other types"),
    ],
}
TOTALS = {"commute": "commute_T000", "education": "edu_T10", "households": "hh_T1010"}  # workforce, age: the sum
ROW_LABELS = {
    "workforce": "Employed residents 15+ by occupation",
    "age": "Residents by age",
    "commute": "Commuters 12+ by how they get to work",
    "education": "Korean adults 25+ by education",
    "households": "Households by type",
}
AGE_BANDS = {"child": (0, 18), "young": (18, 35), "midlife": (35, 65), "elder": (65, 101)}


def largest_remainder(values: dict[str, float], n: int) -> dict[str, int]:
    """Integer counts summing exactly to n, proportional to `values` (Hamilton's method).

    Ties in the remainders go to the larger value, then to the earlier key, so the result is deterministic.
    Negative values count as 0. All-zero input → all zeros.
    """
    keys = list(values)
    vals = [max(0.0, float(values[k] or 0)) for k in keys]
    total = sum(vals)
    if total <= 0 or n <= 0:
        return {k: 0 for k in keys}
    quotas = [v * n / total for v in vals]
    base = [math.floor(q) for q in quotas]
    left = n - sum(base)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - base[i]), -vals[i], i))
    for i in order[:left]:
        base[i] += 1
    return dict(zip(keys, base))


def _value(rec: dict, spec: dict) -> float | None:
    """Sum of a category's lines (male + female when `female`), or None if any line is missing."""
    total = 0.0
    for sign, lines in ((1, spec["plus"]), (-1, spec["minus"])):
        for l in lines:
            for off in ([0, spec["female"]] if spec["female"] else [0]):
                v = rec.get(f"{spec['table']}_{l + off:03d}")
                if v is None:
                    return None
                total += sign * v
    return max(total, 0.0)


def row(rec: dict | None, name: str) -> dict | None:
    if not rec:
        return None
    counts = {}
    if name == "age":
        dist = rec.get("age_dist")
        if not dist:
            return None
        counts = {k: round(sum(dist[a:b])) for k, (a, b) in AGE_BANDS.items()}
    else:
        for g in GROUPS[name]:
            vals = [rec.get(f) for f in g["_plus"] + g["_minus"]]
            if any(v is None for v in vals):
                return None
            counts[g["key"]] = round(max(sum(rec[f] for f in g["_plus"]) - sum(rec[f] for f in g["_minus"]), 0))
    withheld = round(rec.get(f"x_{name}") or 0)
    # With withheld cells (counted as 0) the published total no longer matches its parts: use their sum.
    total = rec.get(TOTALS[name]) if name in TOTALS and not withheld else sum(counts.values())
    if not total or total <= 0:
        return None
    total = round(total)
    out = {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()}}
    if withheld:
        out["withheld"] = withheld
    if name in FIGURES:
        out["figures"] = largest_remainder(counts, FIGURES[name])
    if name == "age":
        out["median"] = median_age(rec["age_dist"])
    if name == "education":
        out["bachelors_plus"] = round((counts["bachelors"] + counts["graduate"]) / total, 4)
    if name == "households":
        out["one_person"] = out["shares"]["one_person"]
    return out


def specialists(r: dict, nat: dict) -> list[dict]:
    hi, lo = [], []
    for name in GROUPS:
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        for k, n in a["counts"].items():
            s, ns = n / a["total"], b["counts"][k] / b["total"]
            if not ns or (s < MIN_SHARE and ns < MIN_SHARE):
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= SPECIALIST_HIGH:
                hi.append(item)
            elif ratio <= SPECIALIST_LOW:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[:MAX_HIGH] + lo[:MAX_LOW]


def full_row(rec: dict | None, nat: dict | None) -> dict | None:
    parts = {name: row(rec, name) for name in GROUPS}
    if all(v is None for v in parts.values()):
        return None
    if nat is not None:
        parts["specialists"] = specialists(parts, nat)
    return parts


def area_records(units: Units) -> tuple[dict[str, Totals], set[str]]:
    """Every table field summed per unit and per province (Totals)."""
    payload = load_interim_payload("kosis_citizens")["data"]
    sums: dict[str, Totals] = {}

    def add(prov, name, rec):
        for f, v in rec.items():
            if f not in ("code", "name"):
                sums.setdefault(f, Totals(f)).add(units, prov, name, v)
    for r in payload["occupation"]:
        if len(r["code"]) == 4 and r["code"][:2] in STATS_SIDO:
            add(STATS_SIDO[r["code"][:2]], r["name"], r)
    for r, prov in leaf_rows(payload["census"], "stats"):
        add(prov, r["name"], r)
    return sums, {r["code"] for r in payload["census"]}


def city_record(city: dict, sums: dict[str, Totals], age: dict[str, list]) -> dict:
    """A city's sums: a whole province's (Seoul, …, Sejong), else its units' (None when a unit has no value)."""
    p = city["id"][:2]
    whole = p in WHOLE_PROVINCE and city["id"] == f"{p}000"
    members = city.get("counties") or []
    rec = {}
    for f, t in sums.items():
        if whole:
            rec[f] = t.provinces.get(p)
        else:
            vals = [t.units.get(u) for u in members]
            rec[f] = None if not vals or any(v is None for v in vals) else sum(vals)
    dists = [age.get(u) for u in members]
    rec["age_dist"] = None if not dists or any(d is None for d in dists) else [sum(x) for x in zip(*dists)]
    return rec


def build() -> None:
    bounds = load_interim("korea_boundaries")
    units = Units(bounds["counties"])
    sums, _ = area_records(units)
    age = {u: r["age_dist"] for u, r in load_interim_payload("_units")["data"]["units"].items()}
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    nat_rec = {f: sum(v for v in t.provinces.values() if v is not None) for f, t in sums.items()}
    nat_rec["age_dist"] = [sum(x) for x in zip(*(d for d in age.values() if d))]
    national = full_row(nat_rec, None)
    national["specialists"] = []
    out = {c["id"]: full_row(city_record(c, sums, age), national) for c in cities}
    groups = {name: [{k: v for k, v in g.items() if not k.startswith("_")} for g in gs] for name, gs in GROUPS.items()}
    payload = load_interim_payload("kosis_citizens")
    year = payload["data"]["census_year"]
    doc = {
        "version": 1,
        "vintage": payload.get("vintage") or f"census {year}",
        "year": year,
        "sources": ["kosis_citizens", "kosis_age"],
        "figures": dict(FIGURES),
        "rows": dict(ROW_LABELS),
        "groups": groups,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so each row adds up exactly. A "
                    f"specialist is a category whose share is at least {SPECIALIST_HIGH:g}× or at most "
                    f"{SPECIALIST_LOW:g}× the national share (categories under {MIN_SHARE:.0%} both here and "
                    f"nationally are skipped); up to {MAX_HIGH} over- and {MAX_LOW} under-represented are listed. "
                    f"Occupations come from a sample survey ({payload['data']['occupation_period']}); ages are "
                    f"November 2026 registrations; commuting, education and households are the {year} census. "
                    f"Commute shares are of commuters, not of all residents.",
        },
        "national": national,
        "cities": out,
    }
    write_web("citizens.json", doc)
    print(f"    {len(out)} cities, {sum(1 for v in out.values() if v is None)} without any row; null rows: "
          + ", ".join(f"{n} {sum(1 for v in out.values() if v and v[n] is None)}" for n in GROUPS))


# ---------------------------------------------------------------------------------------------- check


def _check_row(cid: str, r: dict, bad) -> None:
    for name in GROUPS:
        if name not in r:
            bad(f"{cid}: missing row {name!r}")
            continue
        v = r[name]
        if v is None:
            continue
        keys = [g["key"] for g in GROUPS[name]]
        if list(v.get("counts", {})) != keys or list(v.get("shares", {})) != keys:
            bad(f"{cid}: {name} categories differ from groups")
            continue
        if any(x is None or x < 0 for x in v["counts"].values()):
            bad(f"{cid}: {name} has negative or null counts")
        if abs(sum(v["counts"].values()) - v["total"]) > max(2, 0.001 * v["total"]):
            bad(f"{cid}: {name} counts sum {sum(v['counts'].values())} != total {v['total']}")
        if name in FIGURES:
            f = v.get("figures") or {}
            if list(f) != keys or sum(f.values()) != FIGURES[name]:
                bad(f"{cid}: {name} figures must cover every category and sum to {FIGURES[name]}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "citizens.json"
    if not p.exists():
        return [("NOTE", "citizens.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"citizens.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", f"citizens.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "citizens.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "figures", "groups", "national", "cities"):
        if k not in doc:
            bad(f"missing key {k!r}")
    if out:
        return out
    sp = web_dir / "sources.json"
    if sp.exists() and isinstance(doc["sources"], list):
        try:
            known = {x.get("id") for x in json.loads(sp.read_text(encoding="utf-8")) if isinstance(x, dict)}
        except (ValueError, AttributeError):
            known = None
        if known is not None and set(doc["sources"]) - known:
            out.append(("WARN", f"citizens.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if doc["figures"] != FIGURES:
        bad(f"figures {doc['figures']} != {FIGURES}")
    for name, gs in GROUPS.items():
        got = [g.get("key") for g in doc["groups"].get(name, [])]
        if got != [g["key"] for g in gs]:
            bad(f"groups.{name} keys {got} differ from the contract")
        for g in doc["groups"].get(name, []):
            if not g.get("label") or not g.get("lines"):
                bad(f"groups.{name}.{g.get('key')}: label and lines are required")
    if not isinstance(doc["national"], dict):
        bad("national row missing")
    else:
        _check_row("national", doc["national"], bad)
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    cp = web_dir / "cities.json"
    if cp.exists():
        try:
            ids = {c.get("id") for c in json.loads(cp.read_text(encoding="utf-8")) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            ids = None
        if ids is not None:
            if ids - set(cities):
                bad(f"{len(ids - set(cities))} cities.json ids missing, e.g. {sorted(ids - set(cities))[:3]}")
            if set(cities) - ids:
                bad(f"{len(set(cities) - ids)} ids not in cities.json")
    n_null = 0
    row_null = {name: 0 for name in GROUPS}
    for cid, r in cities.items():
        if r is None:
            n_null += 1
            continue
        _check_row(cid, r, bad)
        for name in GROUPS:
            if r.get(name) is None:
                row_null[name] += 1
    if any(lv == "FAIL" for lv, _ in out[:50]):
        return out[:50]
    out.append(("PASS", f"citizens.json: {len(cities)} cities, {n_null} with no citizen rows"))
    out.append(("NOTE", "citizens.json: cities without a row: "
                + ", ".join(f"{k} {v}" for k, v in row_null.items())))
    return out

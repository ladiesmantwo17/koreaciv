"""Districts: real industry specialisation (SGIS establishment census) as strategy-game districts, per city and per
si-gun-gu.

Workers come from the Census on Establishments (sources/sgis.py), counted where they work, by KSIC code. A city's
workers in an industry add up its si-gun-gu: for the cities that are a whole province (Seoul, Busan, …, Sejong, and
Gwangju) every row of that province, so Incheon's pre-2026 gu still count; for a si, the rows that match its units
(a si split into general districts comes back one row per district, "수원시 장안구"). Rows SGIS withheld for
confidentiality are left out of a sum, so such a value is a lower bound (`suppressed` counts them, `lower_bound`
flags it); a value with no disclosed row at all is null, never 0. A si-gun-gu missing from an answer has no
establishment in that industry (0).

Location quotient (LQ) = (the city's workers in the district's industries ÷ its workers in all industries) ÷ (the
same ratio for the nation). National figures are the provinces' published totals, withheld workers included.

The rule (published in the file as `rule`):
* A district's score is the LQ of the sum of its industries (`ksic`).
* It **appears** when that LQ is at least MIN_LQ and it has at least MIN_JOBS workers or MIN_SHARE of the city's
  workers ("broad"), or when one of its listed specialities (`sub`) has an LQ of at least SPECIALTY_LQ with at least
  SPECIALTY_JOBS workers or SPECIALTY_SHARE of the city's workers, and never under MIN_JOBS ("specialty": e.g. Geoje's
  shipyards inside an Industrial zone).
* Districts are ranked by strength = workers above the national norm (emp - emp / LQ), taking the larger of the
  district's and its qualifying specialty's; up to MAX_PER_CITY are kept. Harbor needs a footprint hex on or next to
  water, or on a mapped river.
* The city type `badge` comes from the strongest district, unless another listed district is extreme (LQ >=
  BADGE_LQ and >= BADGE_SHARE of the city's workers), in which case the strongest such district wins. Its label is
  the speciality's nickname when one qualifies, else the district's generic nickname. No district → no badge
  ("diversified").
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import GWANGJU, WHOLE_PROVINCE
from .stats import STATS_SIDO, Units

REQUIRES = ["sgis", "_world", "korea_boundaries", "cities.json", "world.json"]
PRODUCES = ["districts.json"]

MIN_LQ = 1.25
MIN_JOBS = 1000
MIN_SHARE = 0.01
SPECIALTY_LQ = 3.0
SPECIALTY_JOBS = 5000      # a speciality alone makes a district only when it is a real share of the city:
SPECIALTY_SHARE = 0.005    # at least this many workers, or this share of the city's workers
MAX_PER_CITY = 5
TOP_INDUSTRIES = 8
BADGE_LQ = 6.0
BADGE_SHARE = 0.03

RULE_TEXT = (
    f"A district appears when the workers in its industries have a location quotient (the city's share of workers "
    f"in them divided by the national share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or "
    f"{MIN_SHARE:.0%} of the city's workers, or when one of its listed specialities has a location quotient of at "
    f"least {SPECIALTY_LQ:g} with at least {SPECIALTY_JOBS:,} workers or {SPECIALTY_SHARE:.1%} of the city's workers "
    f"(and never fewer than {MIN_JOBS:,}). Districts are ranked by how many workers they have above the national norm "
    f"(workers minus workers divided by the quotient); up to {MAX_PER_CITY} per city. A Harbor also needs a city hex "
    f"on or next to water or a mapped river. Workers are counted where they work (Census on Establishments); figures "
    f"Statistics Korea withheld are left out, so such values are lower bounds. Power workers leave out the owners of "
    f"one-person solar plants (workers minus establishments). The city type is named after the "
    f"strongest district, or after a listed district with a quotient of at least {BADGE_LQ:g} and at least "
    f"{BADGE_SHARE:.0%} of the city's workers when there is one, and labelled by its speciality when one passes; "
    f"'Capital city' goes only to the national capital."
)

# KSIC titles of the codes used (sources/sgis.py CODES), in English.
TITLES = {
    "M70": "Research & development", "J582": "Software publishing", "J62": "Computer programming & consultancy",
    "J63": "Information services & data processing", "P853": "Universities & colleges", "K": "Finance & insurance",
    "K6612": "Securities & futures brokerage", "K65": "Insurance & pension funds", "C": "Manufacturing", "B": "Mining",
    "C30": "Motor vehicles", "C261": "Semiconductors", "C21": "Pharmaceuticals", "C19": "Oil refining & coke",
    "C24": "Basic metals (steel)", "C311": "Shipbuilding", "H50": "Water transport", "H5292": "Port & shipping services",
    "R90": "Creative arts & culture", "J59": "Film, video & music", "J60": "Broadcasting",
    "R91": "Sports & recreation", "I55": "Accommodation", "R9124": "Casinos & gambling", "H51": "Air transport",
    "H5293": "Airport & air transport services", "C313": "Aircraft & spacecraft",
    "O841": "General government administration", "O842": "Social & economic policy administration",
    "O844": "Justice, police & public order", "O845": "Social security administration",
    "D35": "Electricity, gas & steam", "E36": "Water supply", "D351": "Power generation",
}


def _d(id, name, color, ksic, sub, badge, labels, description, caveat=None):
    return {
        "id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "ksic": ksic,
        "sub": sub, "badge": {"id": badge[0], "label": badge[1], "labels": labels},
        "description": description, "caveat": caveat,
    }


CATALOG = [
    _d("campus", "Campus", "#4a7bd0", ["M70", "J582", "J62", "J63", "P853"],
       {"M70": "Research labs", "P853": "Universities", "J582": "Software", "J62": "Computer services",
        "J63": "Data & information services"},
       ("scientific", "Knowledge city"),
       {"M70": "Research city", "P853": "College town", "J582": "Tech city", "J62": "Tech city", "J63": "Tech city"},
       "Science and technology: research and development, universities and colleges, software publishers, "
       "programming and information services."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["K"],
       {"K6612": "Securities & brokerage", "K65": "Insurance"},
       ("commercial", "Finance city"), {"K6612": "Finance capital", "K65": "Insurance city"},
       "Finance and insurance: banks, securities and futures brokers, insurers and pension funds."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["C", "B"],
       {"C30": "Motor vehicles", "C261": "Semiconductors", "C21": "Pharmaceuticals", "C19": "Oil refining",
        "C24": "Steel & metals", "C311": "Shipbuilding"},
       ("industrial", "Factory town"),
       {"C30": "Motor city", "C261": "Chip city", "C21": "Pharma city", "C19": "Refinery town", "C24": "Steel town",
        "C311": "Shipyard town"},
       "Manufacturing plus mining (the strategy-game home of power plants)."),
    _d("harbor", "Harbor", "#2f8fb0", ["H50", "H5292"],
       {"H50": "Shipping lines", "H5292": "Port services"},
       ("maritime", "Port city"), {"H50": "Port city", "H5292": "Port city"},
       "Water transport: shipping lines, and port and harbour services (terminals, cargo handling, pilots).",
       "Only for cities with a hex on or next to water or a mapped river."),
    _d("theater_square", "Theater square", "#a15bc4", ["R90", "J59", "J60"],
       {"R90": "Arts & culture", "J59": "Film & music", "J60": "Broadcasting"},
       ("cultural", "Arts city"), {"R90": "Arts city", "J59": "Film capital", "J60": "Media city"},
       "Culture and media: creative arts, libraries and museums, film, video and music studios, broadcasters."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a", ["R91", "I55"],
       {"R9124": "Casinos", "R91": "Sports & recreation", "I55": "Hotels & resorts"},
       ("entertainment", "Resort city"), {"R9124": "Casino town", "R91": "Resort city", "I55": "Resort city"},
       "Leisure: sports facilities, theme parks, ski and golf resorts, casinos, plus hotels and other lodging."),
    _d("aerodrome", "Aerodrome", "#6a8fb8", ["H51", "H5293", "C313"],
       {"H51": "Airlines", "H5293": "Airport services", "C313": "Aerospace"},
       ("aviation", "Air hub"), {"H51": "Air hub", "H5293": "Air hub", "C313": "Aerospace city"},
       "Aviation: airlines, airport and air transport services, and aircraft and spacecraft manufacturing."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["O841", "O842", "O844", "O845"],
       {"O841": "Government offices", "O842": "Policy ministries", "O844": "Courts & police",
        "O845": "Social security"},
       ("governmental", "Government town"),
       {"O841": "Government town", "O842": "Government town", "O844": "Government town", "O845": "Government town"},
       "Public administration: central and local government offices, policy ministries, courts and police, social "
       "security agencies. Foreign affairs and defence (KSIC 843) are left out.",
       "Local government offices are in every si-gun-gu, so only a clear concentration shows."),
    _d("aqueduct", "Aqueduct & dam", "#3aa0a0", ["D35", "E36"],
       {"D351": "Power plants", "E36": "Waterworks"},
       ("utility", "Utility town"), {"D351": "Power town", "E36": "Waterworks town"},
       "Utilities: electric power generation and distribution, gas and steam supply, and water supply.",
       "Power counts leave out one-person establishments (owner-run solar plants): workers minus establishments."),
]
BY_ID = {d["id"]: d for d in CATALOG}
IDS = [d["id"] for d in CATALOG]


# Power: thousands of small solar plants are registered as establishments of one person (their owner), which made
# farm towns look like power towns. Power counts leave them out: workers minus establishments (one per plant).
NET_OF_OWNERS = {"D35", "D351"}


class Metrics:
    """Adds up SGIS rows (Statistics Korea si-gun-gu codes) for a set of rows."""

    def __init__(self, sg: dict):
        self.w = {}
        for code, vals in sg["workers"].items():
            est = sg["establishments"][code]
            self.w[code] = {r: (None if v is None else max(v - (est.get(r) or 0), 0)) if code in NET_OF_OWNERS else v
                            for r, v in vals.items()}
        self.nat = {}
        for code, t in sg["province_totals"].items():
            n = sum(v for v in t.values() if v is not None)
            if code in NET_OF_OWNERS:
                n -= sum(v for v in sg["province_establishments"][code].values() if v is not None)
            self.nat[code] = n
        self.us_emp = self.nat["all"]

    def total(self, rows: list[str]) -> int | None:
        vals = [self.w["all"][r] for r in rows if self.w["all"].get(r) is not None]
        return sum(vals) if vals else None

    def industry(self, codes: list[str], rows: list[str]) -> dict:
        """{emp, suppressed} over rows; emp None when every row with establishments was withheld."""
        emp = suppressed = disclosed = 0
        for r in rows:
            sup = False
            for c in codes:
                if r not in self.w[c]:
                    continue  # no establishment: 0 workers
                v = self.w[c][r]
                if v is None:
                    sup = True
                else:
                    emp += v
            if sup:
                suppressed += 1
            else:
                disclosed += 1
        if disclosed == 0 and suppressed > 0 and emp == 0:
            return {"emp": None, "suppressed": suppressed}
        return {"emp": emp, "suppressed": suppressed}

    def us(self, codes: list[str]) -> int:
        return sum(self.nat[c] for c in codes)


def _r(x, nd=3):
    return None if x is None else round(x, nd)


def lq(emp, total, us_emp, us_total):
    if emp is None or not total or not us_emp or not us_total:
        return None
    return (emp / total) / (us_emp / us_total)


def excess(emp, q) -> float:
    """Workers above the national norm: emp - emp / LQ (0 when LQ <= 1)."""
    return emp * (1 - 1 / q) if emp and q and q > 1 else 0.0


def evaluate(m: Metrics, rows: list[str], total: int | None, wet: bool = True) -> list[dict]:
    """Every district that passes the rule for this set of rows, strongest first (max MAX_PER_CITY)."""
    out = []
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        v = m.industry(d["ksic"], rows)
        if v["emp"] is None:
            continue
        dlq = lq(v["emp"], total, m.us(d["ksic"]), m.us_emp)
        share = v["emp"] / total
        broad = dlq is not None and dlq >= MIN_LQ and (v["emp"] >= MIN_JOBS or share >= MIN_SHARE)
        subs = []
        for code in d["sub"]:
            s = m.industry([code], rows)
            if s["emp"] is None or s["emp"] < MIN_JOBS:
                continue
            slq = lq(s["emp"], total, m.us([code]), m.us_emp)
            if slq is not None and slq > 1:
                subs.append((code, slq, s["emp"], excess(s["emp"], slq), s["suppressed"] > 0))
        special = [x for x in subs if x[1] >= SPECIALTY_LQ
                   and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best_sub = max(special or subs, key=lambda x: x[3], default=None)
        specialty = bool(special)
        if not (broad or specialty):
            continue
        strength = max(excess(v["emp"], dlq) if broad else 0, best_sub[3] if specialty else 0)
        out.append({
            "id": d["id"], "lq": _r(dlq, 2), "emp": v["emp"], "share": _r(share, 4),
            "sub": best_sub[0] if best_sub else None, "sub_lq": _r(best_sub[1], 2) if best_sub else None,
            "sub_emp": best_sub[2] if best_sub else None,
            "sub_lower_bound": bool(best_sub[4]) if best_sub else None,
            "via": "broad" if broad else "specialty", "strength": round(strength),
            "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0,
        })
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_district(dists: list[dict]) -> dict | None:
    """The district the city type is named after: the strongest, unless a listed district is extreme."""
    if not dists:
        return None
    extreme = [d for d in dists if d["lq"] is not None and d["lq"] >= BADGE_LQ and (d["share"] or 0) >= BADGE_SHARE]
    return max(extreme, key=lambda d: d["strength"]) if extreme else dists[0]


def badge_for(best: dict | None, capital: bool = False) -> dict | None:
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best["sub"]
    use_sub = sub is not None and best["sub_lq"] is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if capital and d["id"] == "government_plaza":
        label = "Capital city"
    if use_sub:
        ge = "≥" if best.get("sub_lower_bound") else ""
        text = f"{d['sub'][sub]}: {ge}{best['sub_lq']:.1f}× the national share of workers"
    else:
        ge = "≥" if best.get("lower_bound") else ""
        text = f"{d['name']}: {ge}{best['lq']:.1f}× the national share of workers"
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "text": text, "basis": "sgis"}


def wet_cities(cities: list[dict], world_i: dict, world: dict) -> set[str]:
    """Ids of cities with a footprint hex on or next to water, or on a mapped river."""
    grid = HexGrid(**world_i["grid"])
    water = world_i["water"]
    river_cells = set()
    for r in world.get("rivers") or []:
        pts = r.get("pts") or []
        for i in range(0, len(pts) - 2, 2):
            x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / 4))
            for k in range(n + 1):
                c = grid.cell_at(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                if c is not None and 0 <= c < len(water):
                    river_cells.add(c)
    out = set()
    for c in cities:
        cells = c.get("footprint") or ([c["cell"]] if c.get("cell") is not None else [])
        for cell in cells:
            if cell in river_cells or any(water[n] > 0 for n in [cell, *grid.neighbours(cell)]):
                out.add(c["id"])
                break
    return out


def unit_rows(names: dict[str, str], units: Units) -> tuple[dict[str, list[str]], list[str]]:
    """{map unit: [SGIS row codes]} and the rows that match no unit. A general district row ("수원시 장안구")
    belongs to its city ("수원시")."""
    out: dict[str, list[str]] = {}
    unmatched = []
    for code, name in names.items():
        if len(code) != 5:
            continue
        prov = STATS_SIDO.get(code[:2])
        first = name.split(" ")[0]
        u = units.match(prov, first if " " in name and first.endswith("시") else name) if prov else None
        if u:
            out.setdefault(u, []).append(code)
        else:
            unmatched.append(f"{code} {name}")
    return out, unmatched


def city_rows(city: dict, names: dict[str, str], by_unit: dict[str, list[str]]) -> list[str]:
    """The SGIS rows that make up a city: a whole province's rows, Gwangju's (statistics province 24), or its units'."""
    p = city["id"][:2]
    if city["id"] == GWANGJU[0]:
        return [c for c in names if len(c) == 5 and c[:2] == "24"]
    if p in WHOLE_PROVINCE and city["id"] == f"{p}000":
        return [c for c in names if len(c) == 5 and STATS_SIDO.get(c[:2]) == p]
    return [r for u in city.get("counties") or [] for r in by_unit.get(u, [])]


def build() -> None:
    payload = load_interim_payload("sgis")
    sg = payload["data"]
    world_i = load_interim("_world")
    bounds = load_interim("korea_boundaries")
    cities = json.loads((WEB_DATA / "cities.json").read_text(encoding="utf-8"))
    world = json.loads((WEB_DATA / "world.json").read_text(encoding="utf-8"))
    m = Metrics(sg)
    wet = wet_cities(cities, world_i, world)
    by_unit, unmatched = unit_rows(sg["names"], Units(bounds["counties"]))
    print(f"    {len(by_unit)} units matched; unmatched rows: {', '.join(unmatched) or 'none'}")

    detail = [c for c in sg["codes"] if len(c) > 1 and c not in ("K",)]
    industries = {c: {"title": TITLES[c], "us_emp": m.nat[c]} for c in sg["codes"]}

    out_cities: dict[str, dict] = {}
    for c in cities:
        rows = city_rows(c, sg["names"], by_unit)
        total = m.total(rows)
        if total is None:
            out_cities[c["id"]] = None
            continue
        top = []
        for code in detail:
            v = m.industry([code], rows)
            if v["emp"] is None or v["emp"] < MIN_JOBS:
                continue
            ilq = lq(v["emp"], total, m.nat[code], m.us_emp)
            if ilq is None:
                continue
            top.append({"ksic": code, "emp": v["emp"], "lq": _r(ilq, 2),
                        "suppressed": v["suppressed"], "lower_bound": v["suppressed"] > 0})
        top.sort(key=lambda r: -r["lq"])
        dists = evaluate(m, rows, total, c["id"] in wet)
        out_cities[c["id"]] = {
            "emp": total, "rows": len(rows), "top": top[:TOP_INDUSTRIES], "districts": dists,
            "badge": badge_for(badge_district(dists), bool(c.get("capital"))),
        }

    out_counties = {}
    for u, rows in sorted(by_unit.items()):
        t = m.total(rows)
        if t:
            out_counties[u] = {"emp": t, "districts": [[d["id"], d["lq"], d["emp"]] for d in evaluate(m, rows, t, True)]}

    catalog = [dict(d, ksic=list(d["ksic"])) for d in CATALOG]
    doc = {
        "version": 1,
        "vintage": payload.get("vintage") or sg["vintage"],
        "year": sg["year"],
        "sources": ["sgis"],
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": SPECIALTY_LQ,
                 "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE,
                 "max_per_city": MAX_PER_CITY, "harbor_needs_water": True, "badge_lq": BADGE_LQ,
                 "badge_share": BADGE_SHARE, "text": RULE_TEXT,
                 "county_note": "Si-gun-gu districts use the same rule without the Harbor water test."},
        "catalog": catalog,
        "industries": industries,
        "national": {"emp": m.us_emp},
        "cities": out_cities,
        "counties": out_counties,
    }
    write_web("districts.json", doc)
    n_badge = sum(1 for v in out_cities.values() if v and v["badge"])
    print(f"    {len(out_cities)} cities, {n_badge} with a city type, {len(out_counties)} si-gun-gu")


# ---------------------------------------------------------------------------------------------- check


def check(web_dir: Path) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    p = web_dir / "districts.json"
    if not p.exists():
        return [("NOTE", "districts.json: missing (optional, skipped)")]
    out: list[tuple[str, str]] = []
    bad = lambda m: out.append(("FAIL", f"districts.json: {m}"))  # noqa: E731
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [("FAIL", f"districts.json: invalid JSON ({exc})")]
    if not isinstance(doc, dict):
        return [("FAIL", "districts.json: top level is not an object")]
    for k in ("version", "vintage", "year", "sources", "rule", "catalog", "industries", "national", "cities", "counties"):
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
            out.append(("WARN", f"districts.json: sources missing from sources.json: {sorted(set(doc['sources']) - known)}"))
    if doc["version"] != 1:
        bad(f"version {doc['version']!r} != 1")
    if not isinstance(doc["sources"], list) or not doc["sources"]:
        bad("sources must be a non-empty list")
    if not isinstance(doc["rule"], dict) or not isinstance(doc["rule"].get("text"), str):
        bad("rule.text missing")
    cat = doc["catalog"]
    ids = [d.get("id") for d in cat] if isinstance(cat, list) else []
    if ids != IDS:
        bad(f"catalog ids {ids} != {IDS}")
    for d in cat if isinstance(cat, list) else []:
        for k in ("name", "icon", "color", "ksic", "sub", "badge", "description"):
            if k not in d:
                bad(f"catalog {d.get('id')}: missing {k!r}")
    industries = doc["industries"] if isinstance(doc["industries"], dict) else {}
    cities_path = web_dir / "cities.json"
    city_ids = None
    if cities_path.exists():
        try:
            city_ids = {c.get("id") for c in json.loads(cities_path.read_text(encoding="utf-8")) if isinstance(c, dict)}
        except (ValueError, TypeError, AttributeError):
            city_ids = None
    cities = doc["cities"] if isinstance(doc["cities"], dict) else {}
    if city_ids is not None:
        missing = city_ids - set(cities)
        extra = set(cities) - city_ids
        if missing:
            bad(f"{len(missing)} cities.json ids missing, e.g. {sorted(missing)[:3]}")
        if extra:
            bad(f"{len(extra)} ids not in cities.json, e.g. {sorted(extra)[:3]}")
    n_null = n_badge = n_lower = 0
    counts = {i: 0 for i in IDS}
    for cid, row in cities.items():
        if row is None:
            n_null += 1
            continue
        if not isinstance(row.get("emp"), (int, float)) or row["emp"] <= 0:
            bad(f"city {cid}: emp must be a positive number")
        dl = row.get("districts")
        if not isinstance(dl, list) or len(dl) > MAX_PER_CITY:
            bad(f"city {cid}: districts must be a list of at most {MAX_PER_CITY}")
            continue
        for d in dl:
            if d.get("id") not in counts:
                bad(f"city {cid}: unknown district {d.get('id')!r}")
                continue
            counts[d["id"]] += 1
            if d.get("emp") is None or d["emp"] <= 0:
                bad(f"city {cid}: district {d['id']} without jobs")
            if d.get("lower_bound") != (d.get("suppressed", 0) > 0):
                bad(f"city {cid}: district {d['id']} lower_bound disagrees with suppressed")
            if d.get("lower_bound"):
                n_lower += 1
        for t in row.get("top") or []:
            if t.get("ksic") not in industries:
                bad(f"city {cid}: top industry {t.get('ksic')!r} not in industries")
        b = row.get("badge")
        if b is not None:
            n_badge += 1
            if not dl or b.get("district") not in {d.get("id") for d in dl}:
                bad(f"city {cid}: badge does not name one of its districts")
        elif dl:
            bad(f"city {cid}: districts but no badge")
    if any(lv == "FAIL" for lv, _ in out):
        return out
    out.append(("PASS", f"districts.json: {len(cities)} cities ({n_null} without establishment data), {n_badge} with a city "
                        f"type, {len(doc['counties'])} si-gun-gu"))
    out.append(("NOTE", "districts.json: cities per district: " + ", ".join(f"{k} {v}" for k, v in counts.items())))
    out.append(("NOTE", f"districts.json: {n_lower} city districts are lower bounds (withheld si-gun-gu left out)"))
    return out

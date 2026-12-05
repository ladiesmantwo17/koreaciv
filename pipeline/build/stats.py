"""KOSIS statistics matched to the map's 2026 provinces and si-gun-gu units (an interim for cities.py and states.py).

The tables come in two code systems and older borders (see sources/kosis.py), so each row is matched by province
and name, not by code:

* province: the Ministry of the Interior's 2-digit code (population), or Statistics Korea's older statistics code
  (STATS_SIDO). Gwangju (29 / 24) and Jeonnam (46 / 36) both become 12, Jeonnam-Gwangju (merged in 2026).
* unit: the si-gun-gu of that province with the same Korean name. A name not found in its province but unique in
  the country is a unit that changed province (Gunwi: Gyeongbuk → Daegu in 2023), so older years follow today's
  borders. General districts (일반구, e.g. 장안구 under 수원시) are skipped: their city's row already counts them.

Every province, and the nation, is the sum of its matched rows, never the published total row, so all years use
the same borders; the published totals are only compared against, and big differences are printed. Rows without a
unit still count for their province: Incheon's old Jung-gu, Dong-gu and Seo-gu, reorganised in 2026 into units
whose borders differ, are only in Incheon's total.
"""

from __future__ import annotations

import re
from collections import Counter

from ..core.store import load_interim, load_interim_payload, save_interim

REQUIRES = ["korea_boundaries", "kosis_population", "kosis_grdp", "kosis_labour", "kosis_establishments"]
PRODUCES = ["_stats"]

# Statistics Korea's province codes → the map's (Ministry of the Interior, 2026) province codes.
STATS_SIDO = {
    "11": "11", "21": "26", "22": "27", "23": "28", "24": "12", "25": "30", "26": "31", "29": "36", "31": "41",
    "32": "51", "33": "43", "34": "44", "35": "52", "36": "12", "37": "47", "38": "48", "39": "50", "12": "12",
}
MOIS_MERGED = {"29": "12", "46": "12"}  # Gwangju and Jeonnam → Jeonnam-Gwangju
TOTAL_TOLERANCE = 0.002  # a sum this close to the published total is not reported


class Units:
    """(province, Korean name) → si-gun-gu unit code of the map."""

    def __init__(self, counties: list[dict]):
        self.prov_of = {c["geoid"]: c["state_fips"] for c in counties}
        self.by_name = {(c["state_fips"], c["name"]): c["geoid"] for c in counties}
        self.in_prov: dict[str, list[str]] = {}
        for c in counties:
            self.in_prov.setdefault(c["state_fips"], []).append(c["geoid"])
        n = Counter(c["name"] for c in counties)
        self.unique = {c["name"]: c["geoid"] for c in counties if n[c["name"]] == 1}
        self.moved: set[str] = set()

    def match(self, prov: str, name: str) -> str | None:
        # "서울 종로구" → "종로구"; GRDP's "통합청주시" and the age table's "창원시(통합)" → "창원시"; NTS "미추홀구(남구)"
        name = re.sub(r"\(.*\)$", "", name.split(" ")[-1]).removeprefix("통합")
        if (prov, name) in self.by_name:
            return self.by_name[(prov, name)]
        if len(self.in_prov.get(prov, ())) == 1:  # Sejong: one unit, named differently by each table
            return self.in_prov[prov][0]
        unit = self.unique.get(name)
        if unit:
            self.moved.add(f"{name} ({prov} → {self.prov_of[unit]})")
        return unit


class Totals:
    """Sums of one measure per unit, per province and for the nation; None where no row had a value."""

    def __init__(self, label: str):
        self.label = label
        self.units: dict[str, float] = {}
        self.provinces: dict[str, float] = {}
        self.unmatched: list[str] = []
        self.missing: list[str] = []

    def add(self, units: Units, prov: str, name: str, value: float | None) -> None:
        unit = units.match(prov, name)
        if unit:
            prov = units.prov_of[unit]
        else:
            self.unmatched.append(f"{prov} {name}")
        if value is None:
            self.missing.append(f"{prov} {name}")
            return
        if unit:
            self.units[unit] = self.units.get(unit, 0) + value
        self.provinces[prov] = self.provinces.get(prov, 0) + value

    def fill(self, units: Units, published: dict[str, float | None]) -> None:
        """Provinces with no matched row take their published total (and so does their unit, if they have one)."""
        for p, v in sorted(published.items()):
            if p in units.in_prov and p not in self.provinces and v is not None:
                self.provinces[p] = v
                if len(units.in_prov[p]) == 1:
                    self.units[units.in_prov[p][0]] = v
                print(f"    {self.label}: {p} has no si-gun-gu rows, uses its province total")

    def nation(self) -> float | None:
        return sum(self.provinces.values()) if self.provinces else None

    def compare(self, published: dict[str, float | None]) -> None:
        """Print where a province (or "00", the nation) differs from its published total."""
        for code, want in sorted(published.items()):
            got = self.nation() if code == "00" else self.provinces.get(code)
            if want and got is not None and abs(got / want - 1) > TOTAL_TOLERANCE:
                print(f"    {self.label}: {code} sums to {got:,.0f}, published {want:,.0f} ({got / want - 1:+.2%})")

    def report(self, n_units: int) -> None:
        print(f"    {self.label}: {len(self.units)}/{n_units} units")
        incheon_old = [u for u in self.unmatched if u.startswith("28 ")]
        other = [u for u in self.unmatched if not u.startswith("28 ")]
        if incheon_old:
            print(f"      Incheon rows on pre-2026 borders (province total only): {', '.join(incheon_old)}")
        if other:
            print(f"      UNMATCHED (province total only): {', '.join(other)}")
        if self.missing:
            print(f"      no value: {', '.join(self.missing[:10])}{' …' if len(self.missing) > 10 else ''}")


def _general_district(code: str, rows: dict) -> bool:
    """A Ministry of the Interior code of a general district (41111 장안구 under 41110 수원시)."""
    parent = rows.get(code[:4] + "0")
    return code[4] != "0" and parent is not None and parent["name"].endswith("시")


def by_province(rows: list[dict], key: str) -> dict[str, float | None]:
    """{map province: value} from a province table in statistics codes (Gwangju + Jeonnam summed into 12)."""
    out: dict[str, float | None] = {}
    for r in rows:
        if r["code"] in STATS_SIDO:
            p, v = STATS_SIDO[r["code"]], r.get(key)
            out[p] = None if v is None or (p in out and out[p] is None) else (out.get(p) or 0) + v
    return out


def build() -> None:
    counties = load_interim("korea_boundaries")["counties"]
    units = Units(counties)

    pop_payload = load_interim_payload("kosis_population")
    pop = pop_payload["data"]
    population = {}
    for y in pop["years"]:
        t = population[str(y)] = Totals(f"population {y}")
        for code, r in pop["rows"].items():
            if len(code) == 5 and not _general_district(code, pop["rows"]):
                t.add(units, MOIS_MERGED.get(code[:2], code[:2]), r["name"], r["pop"].get(str(y)))
    latest = str(pop["years"][-1])
    published = {}
    for code, r in pop["rows"].items():
        if len(code) == 2:
            p = MOIS_MERGED.get(code, code)
            v = r["pop"].get(latest)
            published[p] = None if v is None else (published.get(p) or 0) + v
    population[latest].compare(published)

    grdp_payload = load_interim_payload("kosis_grdp")
    gdp = Totals(f"GRDP {grdp_payload['data']['year']}")
    for r in grdp_payload["data"]["rows"]:
        code = r["code"]
        if len(code) in (5, 7) and r["gdp"] is not None:  # skip discontinued units (e.g. 양주군), empty in this year
            gdp.add(units, STATS_SIDO[code[-5:-3]], r["name"], r["gdp"])
    gdp.compare({STATS_SIDO[r["code"]]: r["gdp"] for r in grdp_payload["data"]["rows"] if len(r["code"]) == 2})
    gdp.fill(units, by_province(grdp_payload["data"]["provinces"], "gdp"))
    # GRDP by industry: provinces (Gwangju + Jeonnam summed into 12), the nation ("00") and the city of Gwangju
    # ("29000", statistics code 24). Si-gun-gu have no industry split.
    ind_rows = grdp_payload["data"]["industries"]
    ind_keys = list(grdp_payload["data"]["industry_labels"])
    flat = [{"code": r["code"], **r["by"]} for r in ind_rows]
    gdp_by_industry = {p: {} for p in set(STATS_SIDO.values())}
    for k in ind_keys:
        for p, v in by_province(flat, k).items():
            gdp_by_industry[p][k] = None if v is None else round(v)
    for code, target in (("00", "00"), ("24", "29000")):
        gdp_by_industry[target] = next(r["by"] for r in ind_rows if r["code"] == code)

    lab_payload = load_interim_payload("kosis_labour")
    lab = {k: Totals(k) for k in ("labour", "employed", "unemployed", "agriculture")}
    for r in lab_payload["data"]["rows"]:
        for k, t in lab.items():
            if k in r:
                t.add(units, STATS_SIDO[r["code"][:2]], r["name"], r[k])

    for k in ("labour", "employed", "unemployed"):
        lab[k].fill(units, by_province(lab_payload["data"]["provinces"], k))

    est_payload = load_interim_payload("kosis_establishments")
    est_rows = est_payload["data"]["rows"]
    keys = sorted({k for r in est_rows for k in r["jobs"]})
    jobs = {k: Totals(f"jobs {k}") for k in keys}
    est_total = Totals("establishment workers")
    for r in est_rows:
        if len(r["code"]) == 4:
            est_total.add(units, STATS_SIDO[r["code"][:2]], r["name"], r["total"])
            for k in keys:
                jobs[k].add(units, STATS_SIDO[r["code"][:2]], r["name"], r["jobs"].get(k))
    published = {}
    for r in est_rows:
        if len(r["code"]) == 2 and r["total"] is not None:
            p = STATS_SIDO[r["code"]]
            published[p] = published.get(p, 0) + r["total"]  # Gwangju + Jeonnam → 12
    est_total.compare(published)

    n_units = len(counties)
    for t in (population[latest], gdp, *lab.values(), est_total):
        t.report(n_units)
    if units.moved:
        print(f"    matched in another province (border changes): {', '.join(sorted(units.moved))}")

    def record(get) -> dict:
        return {
            "pop": {y: get(t) for y, t in population.items()},
            "gdp": get(gdp),
            **{k: get(t) for k, t in lab.items()},
            "jobs_total": get(est_total),
            "jobs": {k: get(t) for k, t in jobs.items()},
        }

    def rnd(v):
        return None if v is None else round(v)

    provinces = sorted({c["state_fips"] for c in counties})
    save_interim(
        "_stats",
        {
            "years": pop["years"],
            "gdp_year": grdp_payload["data"]["year"],
            "jobs_year": est_payload["data"]["year"],
            "labour_period": lab_payload["data"]["period"],
            "farm_period": lab_payload["data"]["farm_period"],
            "vintages": {"population": pop_payload.get("vintage"), "gdp": grdp_payload.get("vintage"),
                         "labour": lab_payload.get("vintage"), "jobs": est_payload.get("vintage")},
            "units": {c["geoid"]: record(lambda t, u=c["geoid"]: rnd(t.units.get(u))) for c in counties},
            "provinces": {p: record(lambda t, p=p: rnd(t.provinces.get(p))) for p in provinces},
            "nation": record(lambda t: rnd(t.nation())),
            "gdp_by_industry": gdp_by_industry,
            "gdp_industries": grdp_payload["data"]["industry_labels"],
        },
    )

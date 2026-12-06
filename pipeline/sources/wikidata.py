"""Wikidata: coordinates (and names) of South Korean places the statistics tables name but do not locate.

KOSIS tables give airports, ports, power plants and national parks by name only; Wikidata (CC0) gives their points.
One SPARQL query per kind, all restricted to items whose country (P17) is South Korea (Q884) and that have a
coordinate (P625):

* airports       – items with an IATA code (P238), with their ICAO code (P239)
* ports          – instances of port (Q44782) or a subclass
* power_plants   – instances of power station (Q159719) or a subclass, with capacity (P2109) when stated
* national_parks – instances of national park (Q46169) or a subclass
* world_heritage – heritage designation (P1435) World Heritage Site (Q9259), with the UNESCO id (P757) and the
                   designation's start time (inscription year)

Labels come in Korean and English. Queries run on QLever's Wikidata mirror; it is not versioned, so the sha256 in the manifest pins a run;
builders match items to table rows by name and list the rows they could not place.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse

from ..core.source import Source, SourceInfo

# QLever's public Wikidata endpoint (University of Freiburg): the same CC0 data as query.wikidata.org, whose
# rate limit (one query a minute or less during outages) made fetches fail.
ENDPOINT = "https://qlever.dev/api/wikidata"
PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""
KOREA = "wd:Q884"
PAUSE_S = 5  # seconds between queries (politeness)
_LABELS = """
  OPTIONAL { ?item rdfs:label ?ko FILTER(LANG(?ko) = "ko") }
  OPTIONAL { ?item rdfs:label ?en FILTER(LANG(?en) = "en") }"""
QUERIES = {
    "airports": f"""SELECT ?item ?ko ?en ?coord ?iata ?icao WHERE {{
  ?item wdt:P238 ?iata; wdt:P17 {KOREA}; wdt:P625 ?coord.
  OPTIONAL {{ ?item wdt:P239 ?icao }}{_LABELS}
}}""",
    "ports": f"""SELECT DISTINCT ?item ?ko ?en ?coord WHERE {{
  ?item wdt:P31/wdt:P279* wd:Q44782; wdt:P17 {KOREA}; wdt:P625 ?coord.{_LABELS}
}}""",
    "power_plants": f"""SELECT DISTINCT ?item ?ko ?en ?coord ?mw WHERE {{
  ?item wdt:P31/wdt:P279* wd:Q159719; wdt:P17 {KOREA}; wdt:P625 ?coord.
  OPTIONAL {{ ?item wdt:P2109 ?mw }}{_LABELS}
}}""",
    "national_parks": f"""SELECT DISTINCT ?item ?ko ?en ?coord WHERE {{
  ?item wdt:P31/wdt:P279* wd:Q46169; wdt:P17 {KOREA}; wdt:P625 ?coord.{_LABELS}
}}""",
    "world_heritage": f"""SELECT DISTINCT ?item ?ko ?en ?coord ?whs ?start WHERE {{
  ?item p:P1435 ?st; wdt:P17 {KOREA}; wdt:P625 ?coord.
  ?st ps:P1435 wd:Q9259.
  OPTIONAL {{ ?st pq:P580 ?start }}
  OPTIONAL {{ ?item wdt:P757 ?whs }}{_LABELS}
}}""",
}


def _point(wkt: str) -> tuple[float, float] | None:
    """'Point(lon lat)' → (lon, lat)."""
    if not wkt.upper().startswith("POINT("):  # WDQS writes "Point(", QLever "POINT("
        return None
    lon, lat = wkt[6:-1].split()
    return float(lon), float(lat)


class Wikidata(Source):
    info = SourceInfo(
        id="wikidata_places",
        title="Wikidata: locations of airports, ports, power plants, national parks and World Heritage sites",
        publisher="Wikidata (Wikimedia Foundation), queried through QLever (University of Freiburg)",
        homepage="https://www.wikidata.org/",
        license="CC0 1.0 (public domain dedication); no attribution required.",
        description="Coordinates and Korean/English names of South Korean airports (by IATA code), ports, power "
        "stations, national parks and UNESCO World Heritage sites, from one SPARQL query per kind.",
        used_for=["Placing airports, ports, power plants, national parks and World Heritage sites on the map"],
    )

    def fetch(self, force=False):
        last = None
        for kind, query in QUERIES.items():
            rel = f"{kind}.json"
            if (self.raw_dir / rel).exists() and not force:
                continue
            url = ENDPOINT + "?" + urllib.parse.urlencode({"query": PREFIXES + query})
            for attempt in range(2):
                if last is not None:  # the service may limit clients to one query a minute
                    time.sleep(max(0.0, PAUSE_S - (time.monotonic() - last)))
                last = time.monotonic()
                try:
                    self.download(url, rel, force=True, headers={"Accept": "application/sparql-results+json"})
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429 or attempt:
                        raise

    def process(self):
        out = {}
        for kind in QUERIES:
            rows = json.loads((self.raw_dir / f"{kind}.json").read_text(encoding="utf-8"))["results"]["bindings"]
            items: dict[str, dict] = {}
            for r in rows:
                qid = r["item"]["value"].rsplit("/", 1)[-1]
                pt = _point(r["coord"]["value"])
                if pt is None:
                    continue
                it = items.setdefault(qid, {"qid": qid, "ko": None, "en": None, "lon": pt[0], "lat": pt[1]})
                for k in ("ko", "en", "iata", "icao", "whs"):
                    if k in r and not it.get(k):
                        it[k] = r[k]["value"]
                if "mw" in r:
                    try:
                        it["mw"] = max(it.get("mw") or 0, float(r["mw"]["value"]))
                    except ValueError:
                        pass
                if "start" in r:
                    year = int(r["start"]["value"][:4])
                    it["year"] = min(it.get("year") or year, year)
            out[kind] = sorted(items.values(), key=lambda x: x["qid"])
        return {"vintage": "Wikidata (query results, see the manifest's fetch date)", **out,
                "_files": [f"{k}.json" for k in QUERIES]}

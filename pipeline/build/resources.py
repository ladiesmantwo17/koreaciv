"""Tile resources: South Korea's power plants, placed on the hex map.

Capacity per plant comes from KEPCO's plant tables (KOSIS, end of 2025); locations from Wikidata. Each table name
is matched to a Wikidata power station of the same fuel by name (`places.match`, with ALIASES where a plant was
renamed or Wikidata has only an English label). A plant Wikidata does not place is left off the map and listed in
`unplaced` (never put at a guessed point). Only meaningful sites: each type has a size threshold (in its
description). Solar and wind farms are not in KEPCO's tables, so they are not shown.

Each item is tagged with its province (`state`) and, if any, the cities.json city holding its hex's si-gun-gu
(`cbsa`), and `summary` totals the mapped sites per type, nationally and per province. `types` is in rank order
(the frontend uses it when only one icon fits a cell).
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web
from .places import Locator, match

REQUIRES = ["_world", "kosis_power", "wikidata_places", "korea_boundaries", "cities.json"]
PRODUCES = ["resources.json"]

PLANT_MIN = {"nuclear": 0, "coal_plant": 500, "gas_plant": 500, "hydro": 100, "pumped_storage": 0}  # MW
SRC = "kosis_power"
ISLAND_RINGS = 3  # a plant on a small island (Yeongheung) goes on the nearest land hex up to this many away
FUEL_TYPE = {"nuclear": "nuclear", "steam": "coal_plant", "gas": "gas_plant", "hydro": "hydro"}
# Words a Wikidata label of each type contains (Korean or English); keeps a coal and a gas plant of one town apart.
KEYWORDS = {
    "nuclear": ("원자력", "Nuclear"),
    "coal_plant": ("화력", "그린파워", "Thermal", "Coal"),
    "gas_plant": ("복합", "천연가스", "열병합", "LNG", "파워", "Combined"),
    "hydro": ("댐", "수력", "Hydro", "Power Plant", "Dam"),
    "pumped_storage": ("양수", "pumped"),
}
SUFFIXES = tuple(sorted({
    "원자력발전소", "복합화력발전소", "화력발전소", "천연가스발전소", "열병합발전소", "양수발전소", "수력발전소", "발전소",
    "댐", "복합", "화력", "양수", "천연가스", "천연복합", " Nuclear Power Plant",
    " pumped-storage power station", " pumped-storage power plant", " Power Plant", " power station"}, key=len,
    reverse=True))
ALIASES = {  # KEPCO name → Wikidata label (matching only; the point is always Wikidata's)
    "한빛": "영광원자력발전소",  # renamed in 2013
    "신한울": "Shin Hanul Nuclear Power Plant",
    "청평양수": "Cheongpyeong pumped-storage power station",
    "삼랑진양수": "Samrangjin pumped-storage power station",
    "무주양수": "Muju pumped-storage power plant",
    "산청양수": "Sancheong pumped-storage power station",
    "청송양수": "Cheongsong pumped-storage power station",
    "예천양수": "Yecheon pumped-storage power station",
    "합천": "Hapcheon Power Plant",
    "당진": "당진화력발전소", "영흥": "영흥화력발전소",  # the town also has a combined-cycle plant
    "인천복합": "인천복합화력발전소", "포천복합": "포천복합화력발전소", "포천천연복합": "포천천연가스발전소",
    "서울복합": "서울화력발전소",  # Seoul combined cycle, built at the Dangin-ri thermal plant
    "평택복합": "평택화력발전소",  # on the Pyeongtaek thermal plant's site
    "파주문산복합": "파주천연가스발전소",  # Paju natural-gas plant, in Munsan
}


def _t(id, name, emoji, color, description):
    return {"id": id, "name": name, "category": "energy", "emoji": emoji, "icon": f"r-{id}", "color": color,
            "unit": "MW", "description": description, "source": SRC}


PLACED = ("Placed at the plant's Wikidata point (a plant on a small island, on the nearest land hex); plants "
          "Wikidata does not locate are left off the map.")
TYPES = [
    _t("nuclear", "Nuclear plant", "☢️", "#e8d44d",
       f"Every nuclear power plant (KEPCO, end of 2025). Value is the plant's installed capacity, all units in "
       f"service. {PLACED}"),
    _t("pumped_storage", "Pumped-storage hydro", "🔄", "#2f7fb8",
       f"Every pumped-storage plant: grid batteries made of two reservoirs (KEPCO). {PLACED}"),
    _t("hydro", "Hydroelectric dam", "💧", "#3fa7d6",
       f"Hydro plants of at least {PLANT_MIN['hydro']} MW installed capacity (KEPCO). {PLACED}"),
    _t("coal_plant", "Coal power plant", "🏭", "#5a5a5a",
       f"Steam (coal-fired) plants of at least {PLANT_MIN['coal_plant']} MW installed capacity (KEPCO). {PLACED}"),
    _t("gas_plant", "Gas power plant", "⚡", "#f08a24",
       f"Combined-cycle and other gas plants of at least {PLANT_MIN['gas_plant']} MW installed capacity (KEPCO). "
       f"{PLACED}"),
]
RANK = {t["id"]: i for i, t in enumerate(TYPES)}
SUMMARY_NOTE = ("Totals of the mapped sites only: each type has a size threshold (see its description) and plants "
                "Wikidata does not locate are left out, so these are not a province's or the nation's full capacity. "
                "Solar and wind farms are not included.")


def type_of(plant: dict) -> str:
    if plant["fuel"] == "hydro" and plant["name_ko"].endswith("양수"):
        return "pumped_storage"
    return FUEL_TYPE[plant["fuel"]]


def candidates(places: list[dict], tid: str) -> list[dict]:
    words = KEYWORDS[tid]
    label = lambda p: f"{p.get('ko') or ''} {p.get('en') or ''}".lower()  # noqa: E731
    out = [p for p in places if any(w.lower() in label(p) for w in words)]
    if tid == "coal_plant":  # "…복합화력발전소" is a gas plant
        out = [p for p in out if "복합" not in label(p)]
    return out


def plants(loc: Locator, power: dict, places: list[dict]) -> tuple[list[dict], list[str]]:
    items, unplaced = [], []
    for p in power["plants"]:
        tid = type_of(p)
        if p["mw"] is None or p["mw"] <= 0 or p["mw"] < PLANT_MIN[tid]:
            continue
        pool = places if p["name_ko"] in ALIASES else candidates(places, tid)  # an alias is explicit
        hit = match(p["name_ko"], pool, SUFFIXES, ALIASES)
        at = hit and loc.place(hit["lon"], hit["lat"], rings=ISLAND_RINGS)
        if not at:
            unplaced.append(f"{p['name_ko']} ({tid}, {p['mw']:g} MW)")
            continue
        units = f"{p['units']} unit{'s' if p['units'] != 1 else ''}, " if p["units"] else ""
        items.append({"type": tid, "name": hit.get("en") or hit.get("ko") or p["name_ko"], "name_ko": p["name_ko"],
                      "value": round(p["mw"]), "detail": f"{units}KEPCO: {p['name_ko']}", "qid": hit["qid"], **at})
    return items, unplaced


def summarize(items: list[dict], types: list[dict]) -> dict:
    """National and per-province {type: {count, value, unit}} over the mapped items."""
    national = {t["id"]: {"count": 0, "value": 0, "unit": t["unit"]} for t in types}
    states: dict[str, dict] = {}
    for it in items:
        rows = [national[it["type"]]]
        if it["state"]:
            rows.append(states.setdefault(it["state"], {}).setdefault(it["type"], {"count": 0, "value": 0, "unit": "MW"}))
        for row in rows:
            row["count"] += 1
            row["value"] += it["value"]
    return {"note": SUMMARY_NOTE, "national": national, "states": dict(sorted(states.items()))}


def build() -> None:
    loc = Locator(load_interim("_world"))
    power = load_interim_payload("kosis_power")
    items, unplaced = plants(loc, power["data"], load_interim_payload("wikidata_places")["data"]["power_plants"])
    # Two plants on one Wikidata item (a shared site) would stack: keep both, they are distinct capacities.
    items.sort(key=lambda it: (RANK[it["type"]], -it["value"]))
    for it in items:
        it.pop("county", None)
    present = {it["type"] for it in items}
    types = [t for t in TYPES if t["id"] in present]
    write_web("resources.json", {"version": 1, "vintage": {"capacity": power["vintage"], "locations": "Wikidata"},
                                 "sources": [SRC, "wikidata_places"], "types": types, "items": items,
                                 "unplaced": unplaced, "summary": summarize(items, types)})
    counts = defaultdict(int)
    for it in items:
        counts[it["type"]] += 1
    mw = sum(it["value"] for it in items)
    print("    " + ", ".join(f"{t['id']} {counts[t['id']]}" for t in TYPES) + f"; {mw:,} MW mapped")
    if unplaced:
        print(f"    ! {len(unplaced)} plants over the threshold without a Wikidata point: {unplaced}")


def check(web_dir: Path) -> list[tuple[str, str]]:
    import json
    p = Path(web_dir) / "resources.json"
    if not p.exists():
        return [("NOTE", "resources.json not built (optional)")]
    doc = json.loads(p.read_text(encoding="utf-8"))
    ids = {t["id"] for t in doc.get("types", [])}
    bad = [it.get("name") for it in doc.get("items", []) if it.get("type") not in ids or not isinstance(it.get("cell"), int)]
    if bad:
        return [("FAIL", f"resources.json: {len(bad)} items with an unknown type or no cell, e.g. {bad[:3]}")]
    out = [("PASS", f"resources.json: {len(doc['items'])} sites of {len(ids)} types")]
    if doc.get("unplaced"):
        out.append(("NOTE", f"resources.json: {len(doc['unplaced'])} plants without a Wikidata point (left off)"))
    return out

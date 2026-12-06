"""Wonders: South Korea's national parks and UNESCO World Heritage sites, each picked by a published rule.

* national_park  – every national park with visitors in the year (Korea National Park Service, via KOSIS), ranked
                   by visitors and placed at its Wikidata point. Sub-areas the table lists separately (Odongdo,
                   part of Hallyeohaesang) are left out.
* world_heritage – every UNESCO World Heritage site in South Korea (Wikidata: heritage designation World Heritage
                   Site, whole properties with a UNESCO id, not their parts), ranked by inscription year. A serial site (royal tombs, seowon, Gaya tumuli) is shown at
                   the one point Wikidata gives it. The tidal flats (getbol) and Jeju's volcanic island are natural
                   sites; the others cultural.

A site Wikidata does not place is left off and listed in `unplaced`. No university rule: no open table ranks Korean
universities by research spending (a data.go.kr key could add one).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web
from .places import Locator, match

REQUIRES = ["_world", "kosis_parks", "wikidata_places", "korea_boundaries", "cities.json"]
PRODUCES = ["wonders.json"]

KINDS = {"natural", "landmark", "university"}
PARK_SUFFIXES = ("국립공원", " National Park")
PARK_SUBAREAS = {"오동도"}  # listed in the visitors table, but part of Hallyeohaesang National Park
NATURAL_WHS = ("갯벌", "화산섬", "Getbol", "Volcanic")
RULES = [
    {"id": "national_park", "kind": "natural", "kinds": ["natural"],
     "text": "Every South Korean national park, ranked by visitors in the year (Korea National Park Service, via "
             "KOSIS). Placed at the park's Wikidata point; visitor counts are as the park service records them "
             "(entrance counters and estimates)."},
    {"id": "world_heritage", "kind": "landmark", "kinds": ["landmark", "natural"],
     "text": "Every UNESCO World Heritage site in South Korea, in order of inscription (Wikidata). Serial sites with "
             "many parts are shown at one point; the tidal flats and Jeju's volcanic island are natural sites."},
]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def parks(loc: Locator, kp: dict, places: list[dict]) -> tuple[list[dict], list[str]]:
    rows = sorted((p for p in kp["parks"] if p["name_ko"] not in PARK_SUBAREAS and p["visits"]),
                  key=lambda p: -p["visits"])
    out, missing = [], []
    for p in rows:
        hit = match(p["name_ko"], places, PARK_SUFFIXES)
        at = hit and loc.place(hit["lon"], hit["lat"])
        if not at:
            missing.append(p["name_ko"])
            continue
        en = hit.get("en") or p["name_ko"]
        out.append({"id": f"np-{_slug(en.replace(' National Park', '')) or hit['qid']}", "name": en,
                    "short": en.replace(" National Park", ""), "name_ko": p["name_ko"], "kind": "natural",
                    "rule": "national_park", "rank": len(out) + 1,
                    "metrics": {"visits": p["visits"], "year": kp["year"], "unit_type": "National Park"},
                    "cells": None, "curated": False, "qid": hit["qid"], **at})
    return out, missing


def heritage(loc: Locator, places: list[dict]) -> tuple[list[dict], list[str]]:
    # Whole properties only: Wikidata also marks parts of serial sites (UNESCO ids like "1498-001", or none).
    rows = [w for w in places if w.get("whs") and w["whs"].isdigit()]
    rows.sort(key=lambda w: (w.get("year") or 9999, w.get("en") or w.get("ko") or ""))
    out, missing = [], []
    for w in rows:
        at = loc.place(w["lon"], w["lat"])
        en = w.get("en") or w.get("ko") or w["qid"]
        if not at:
            missing.append(en)
            continue
        natural = any(k in f"{w.get('ko') or ''} {en}" for k in NATURAL_WHS)
        out.append({"id": f"whs-{w.get('whs') or w['qid']}", "name": en, "short": en.split(",")[0][:40],
                    "name_ko": w.get("ko"), "kind": "natural" if natural else "landmark", "rule": "world_heritage",
                    "rank": len(out) + 1, "metrics": {"inscribed": w.get("year"), "whs": w.get("whs")},
                    "cells": None, "curated": False, "qid": w["qid"], **at})
    return out, missing


def build() -> None:
    loc = Locator(load_interim("_world"))
    kp = load_interim_payload("kosis_parks")
    wd = load_interim_payload("wikidata_places")["data"]
    np, no_park = parks(loc, kp["data"], wd["national_parks"])
    whs, no_whs = heritage(loc, wd["world_heritage"])
    wonders = np + whs
    doc = {
        "version": 1,
        "vintage": {"parks": kp["vintage"], "heritage": "Wikidata (UNESCO World Heritage designations)",
                    "locations": "Wikidata"},
        "sources": ["kosis_parks", "wikidata_places"],
        "rules": RULES,
        "national": {"park_visits": kp["data"]["total"], "park_visits_year": kp["data"]["year"],
                     "world_heritage_sites": len(wd["world_heritage"])},
        "wonders": wonders,
        "unplaced": {"national_park": no_park, "world_heritage": no_whs},
    }
    write_web("wonders.json", doc)
    print(f"    {len(np)} national parks, {len(whs)} World Heritage sites"
          + (f"; ! no Wikidata point: {no_park + no_whs}" if no_park or no_whs else ""))


def check(web_dir) -> list[tuple[str, str]]:
    path = Path(web_dir) / "wonders.json"
    if not path.exists():
        return [("NOTE", "wonders.json not built (optional)")]
    d = json.loads(path.read_text(encoding="utf-8"))
    wpath = Path(web_dir) / "world.json"
    owner = json.loads(wpath.read_text(encoding="utf-8")).get("owner", []) if wpath.exists() else []
    rules = {r["id"]: r for r in d.get("rules") or []}
    bad, ids, ranks = [], set(), Counter()
    for x in d.get("wonders") or []:
        tag = f"wonder {x.get('id')!r}"
        if x.get("id") in ids:
            bad.append(f"{tag}: duplicate id")
        ids.add(x.get("id"))
        r = rules.get(x.get("rule"))
        if r is None or x.get("kind") not in r["kinds"] or x.get("kind") not in KINDS:
            bad.append(f"{tag}: unknown rule or kind not allowed by its rule")
        ranks[(x.get("rule"), x.get("rank"))] += 1
        c = x.get("cell")
        if not isinstance(c, int) or (owner and not (0 <= c < len(owner) and owner[c] >= 0)):
            bad.append(f"{tag}: cell is not land")
    bad += [f"duplicate rank {k}" for k, v in ranks.items() if v > 1]
    if bad:
        return [("FAIL", f"wonders.json: {m}") for m in bad[:12]]
    by = Counter(x["rule"] for x in d["wonders"])
    return [("PASS", "wonders.json: " + ", ".join(f"{k} {v}" for k, v in by.items()))]

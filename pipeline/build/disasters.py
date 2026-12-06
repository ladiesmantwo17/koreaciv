"""Natural disaster damage by province (Ministry of the Interior and Safety, via KOSIS), for the Culture advisor.

Damage in won (current prices) per province and year, from typhoons, heavy rain, heavy snow, strong wind and other
natural hazards. Province-level only: there is no open si-gun-gu series, so there is no disaster lens and no
counties.json column. Gwangju and Jeonnam, separate in the table, are added together (they are one province on this
map, JNG). A province-year KOSIS leaves blank stays null (never 0); "-" (no damage) is 0.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["kosis_disasters", "korea_boundaries"]
PRODUCES = ["disasters.json"]

MERGED = {"광주광역시": "전남광주통합특별시", "전라남도": "전남광주통합특별시"}
RULE = ("Damage from natural disasters (typhoons, heavy rain, heavy snow, strong wind, earthquakes…) as the Ministry "
        "of the Interior and Safety records it, in current won, by province and year. Gwangju and Jeonnam are added "
        "together (one province on this map). Years are not adjusted for inflation; one typhoon can dominate a year.")


def build() -> None:
    src = load_interim_payload("kosis_disasters")
    d = src["data"]
    abbr = {s["name_ko"]: s["abbr"] for s in load_interim("korea_boundaries")["states"]}
    years = [str(y) for y in range(d["years"][0], d["years"][1] + 1)]
    states: dict[str, dict] = {}
    unknown = []
    for name, by_year in d["provinces"].items():
        a = abbr.get(MERGED.get(name, name))
        if not a:
            unknown.append(name)
            continue
        row = states.setdefault(a, {y: 0 for y in years})
        for y in years:
            v = by_year.get(y)
            row[y] = None if v is None or row[y] is None else row[y] + v
    out = {a: {"by_year": row, "total": None if any(v is None for v in row.values()) else sum(row.values())}
           for a, row in sorted(states.items())}
    national = {y: d["national"].get(y) for y in years}
    doc = {"version": 1, "vintage": src["vintage"], "sources": ["kosis_disasters"], "years": [int(years[0]),
           int(years[-1])], "unit": "won (current prices)", "rule": RULE, "states": out,
           "national": {"by_year": national, "total": None if any(v is None for v in national.values())
                        else sum(national.values())}}
    write_web("disasters.json", doc)
    worst = max(out.items(), key=lambda kv: kv[1]["total"] or 0)
    print(f"    {len(out)} provinces, {years[0]}–{years[-1]}; most damage: {worst[0]} ₩{(worst[1]['total'] or 0) / 1e9:,.0f}B"
          + (f"; ! unknown names {unknown}" if unknown else ""))


def check(web_dir) -> list[tuple[str, str]]:
    p = Path(web_dir) / "disasters.json"
    if not p.exists():
        return [("NOTE", "disasters.json not built (optional)")]
    d = json.loads(p.read_text(encoding="utf-8"))
    bad = [a for a, r in d.get("states", {}).items()
           if any(v is not None and (not isinstance(v, (int, float)) or v < 0) for v in r["by_year"].values())]
    if bad:
        return [("FAIL", f"disasters.json: negative or non-numeric damage in {bad}")]
    return [("PASS", f"disasters.json: {len(d['states'])} provinces, {d['years'][0]}–{d['years'][1]}")]

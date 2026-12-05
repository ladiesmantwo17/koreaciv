"""The game-concept → real-data mapping, in one place.

Each yield is defined once here and exported to the browser (nation.json "yields"), so the UI and the Almanac
always describe exactly what was computed. Gold is GRDP; Production, Science and Culture count workers of
establishments by KSIC section, where they work (Establishment Labor Survey); Food counts employed residents in
agriculture, forestry & fishing, where they live (Regional Employment Survey), because farm households are not
establishments and the establishment survey misses most farmers.
"""

from __future__ import annotations

from ..sources.kosis import SECTIONS

INDUSTRIES = {key: label for key, label in SECTIONS.values()}
INDUSTRIES["agriculture"] = "Agriculture, forestry & fishing (employed residents)"


def yield_defs(stats: dict) -> list[dict]:
    """The five yields, with the data years of this build in their descriptions."""
    jobs = f"counted where they work (Establishment Labor Survey {stats['jobs_year']}, KSIC sections"
    return [
        {"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f", "unit": "workers",
         "industries": ["agriculture"],
         "description": "Employed residents working in agriculture, forestry & fishing, counted where they live "
         f"(Regional Employment Survey, {stats['farm_period']}). Suppressed small samples (most of Seoul) are left "
         "out of the sums."},
        {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b",
         "unit": "workers", "industries": ["manufacturing", "construction", "mining"],
         "description": f"Workers in manufacturing, construction and mining, {jobs} C, F and B)."},
        {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "krw",
         "industries": [],
         "description": f"Gross regional domestic product (GRDP) in {stats['gdp_year']}, in current won, counted where "
         "the work is done (Statistics Korea, si-gun-gu GRDP). Provinces and the nation are sums of their si-gun-gu."},
        {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0",
         "unit": "workers", "industries": ["professional", "information"],
         "description": f"Workers in professional, scientific & technical services and information & communication, "
         f"{jobs} M and J)."},
        {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0",
         "unit": "workers", "industries": ["arts"],
         "description": f"Workers in arts, sports & recreation, {jobs} R)."},
    ]


def economy(rec: dict, stats: dict, yields: list[dict]) -> dict:
    """The economic profile of one place from its _stats record (fields without a Korean source are null)."""
    jobs = {**rec["jobs"], "agriculture": rec["agriculture"]}
    out = {}
    for y in yields:
        if y["key"] == "gold":
            out["gold"] = rec["gdp"]
        else:
            vals = [jobs.get(k) for k in y["industries"]]
            out[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    labour, unemployed = rec["labour"], rec["unemployed"]
    return {
        "population": rec["pop"][str(stats["years"][-1])],
        "yields": out,
        "jobs": jobs,
        "employed": rec["employed"],
        "median_income": None,
        "median_rent": None,
        "home_value": None,
        "unemployment": round(unemployed / labour, 4) if labour and unemployed is not None else None,
        "rent_burden": None,
        "gdp": rec["gdp"],
        "gdp_year": stats["gdp_year"],
        "gdp_by_industry": None,
    }

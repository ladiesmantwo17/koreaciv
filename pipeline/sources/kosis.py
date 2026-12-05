"""KOSIS OpenAPI (kosis.kr): population, GRDP, employment and jobs by industry for Korean regions.

One helper (fetch_table) and four sources. Every request pins its period (startPrdDe = endPrdDe) and the period is
part of the cached file name, so `--offline` rebuilds are reproducible. KOSIS answers errors with HTTP 200 and a
JSON object ({"err": ..., "errMsg": ...}); such a body is discarded, never cached. The API key (KOSIS_API_KEY in
.env) is only read when a file has to be downloaded, and fetch.redact() masks it in logs and manifests.

The tables use two region code systems, kept as published here and matched to the map's si-gun-gu units in
build/stats.py: the Ministry of the Interior's codes (population: 11110 = 종로구, 41110 = 수원시, 2-digit provinces)
and Statistics Korea's older statistics codes (GRDP, employment, establishments: 11010 / 1101 = 종로구, 21 = Busan).
"""

from __future__ import annotations

import json
import urllib.parse

from ..core import env
from ..core.source import Source, SourceInfo

DATA_URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
HOMEPAGE = "https://kosis.kr"
LICENSE = ("Statistics published on KOSIS (Korean Statistical Information Service) may be reused with attribution. "
           "Attribution: source: {publisher}, KOSIS 국가통계포털 (https://kosis.kr).")

POP_YEARS = list(range(2015, 2026))  # December of each year (resident registration is monthly)
GRDP_YEAR = 2023  # latest year of the si-gun-gu GRDP table
LABOUR_PERIOD = "202502"  # Regional Employment Survey, 2nd half of 2025
FARM_PERIOD = "202401"  # the survey's industry table ends with the 1st half of 2024
EST_YEAR = 2024  # Establishment Labor Survey (사업체노동실태현황)

# KSIC 11th revision sections in the establishment tables (section O, public administration, is not surveyed).
SECTIONS = {
    "A": ("agriculture", "Agriculture, forestry & fishing"),
    "B": ("mining", "Mining & quarrying"),
    "C": ("manufacturing", "Manufacturing"),
    "D": ("utilities", "Electricity, gas & steam"),
    "E": ("waste", "Water, sewage & waste"),
    "F": ("construction", "Construction"),
    "G": ("trade", "Wholesale & retail trade"),
    "H": ("transportation", "Transportation & storage"),
    "I": ("accommodation", "Accommodation & food services"),
    "J": ("information", "Information & communication"),
    "K": ("finance", "Finance & insurance"),
    "L": ("real_estate", "Real estate"),
    "M": ("professional", "Professional, scientific & technical"),
    "N": ("admin", "Business facilities & support services"),
    "P": ("education", "Education"),
    "Q": ("health", "Health & social work"),
    "R": ("arts", "Arts, sports & recreation"),
    "S": ("other", "Membership organisations, repair & other personal services"),
}


def number(s) -> float | None:
    """A KOSIS DT value as a float; None for the blanks and symbols KOSIS uses for missing cells ('-', 'x', '…')."""
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def fetch_table(src: Source, rel: str, org: str, tbl: str, prd_se: str, period: str, force: bool = False, **objs) -> None:
    """Download one KOSIS table slice to data/raw/<source>/<rel> (unless cached) and make sure it holds rows."""
    if (src.raw_dir / rel).exists() and not force:
        return
    params = {"method": "getList", "apiKey": env.get("KOSIS_API_KEY"), "format": "json", "jsonVD": "Y",
              "orgId": org, "tblId": tbl, "prdSe": prd_se, "startPrdDe": period, "endPrdDe": period, **objs}
    path = src.download(DATA_URL + "?" + urllib.parse.urlencode(params), rel, force=force)
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        rows = None
    if not isinstance(rows, list) or not rows:
        src.discard(rel)
        why = rows.get("errMsg") if isinstance(rows, dict) else "not a JSON list of rows"
        raise RuntimeError(f"KOSIS {org}/{tbl} {period}: {why}")


def load(src: Source, rel: str) -> list[dict]:
    return json.loads((src.raw_dir / rel).read_text(encoding="utf-8"))


def info(id: str, title: str, publisher: str, tables: str, description: str, used_for: list[str]) -> SourceInfo:
    return SourceInfo(id=id, title=title, publisher=f"{publisher} (via KOSIS)", homepage=HOMEPAGE,
                      license=LICENSE.format(publisher=publisher), description=f"{description} KOSIS tables: {tables}.",
                      used_for=used_for)


class KosisPopulation(Source):
    info = info(
        "kosis_population", "Resident registration population (주민등록인구현황)", "Ministry of the Interior and Safety",
        "101/DT_1B040A3", "Registered residents by province and si-gun-gu, December of each year.",
        ["City and province population", "Population growth", "Population series in the City view"])

    def fetch(self, force=False):
        for y in POP_YEARS:
            fetch_table(self, f"pop_{y}12.json", "101", "DT_1B040A3", "M", f"{y}12", force, itmId="T20", objL1="ALL")

    def process(self):
        rows: dict[str, dict] = {}
        for y in POP_YEARS:
            for r in load(self, f"pop_{y}12.json"):
                rec = rows.setdefault(r["C1"], {"name": r["C1_NM"], "name_en": r.get("C1_NM_ENG"), "pop": {}})
                rec["pop"][str(y)] = number(r["DT"])
        return {"vintage": f"resident registration, December {POP_YEARS[0]}–{POP_YEARS[-1]}", "years": POP_YEARS,
                "_files": [f"pop_{y}12.json" for y in POP_YEARS], "rows": rows}


class KosisGrdp(Source):
    info = info(
        "kosis_grdp", "Gross regional domestic product by si-gun-gu (GRDP)", "Statistics Korea",
        "101/DT_1C65_03E, 101/DT_1C91", "GRDP in current prices (million won) of every si-gun-gu, and of every "
        "province (used where a province has no si-gun-gu rows: Sejong).",
        ["Gold (GRDP) of cities and provinces"])
    FILE, PROVINCES = f"grdp_{GRDP_YEAR}.json", f"grdp_provinces_{GRDP_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "101", "DT_1C65_03E", "Y", str(GRDP_YEAR), force, itmId="Z10", objL1="ALL")
        fetch_table(self, self.PROVINCES, "101", "DT_1C91", "Y", str(GRDP_YEAR), force, itmId="T1", objL1="ALL", objL2="Z10")

    def process(self):
        def rows(file):
            return [{"code": r["C1"], "name": r["C1_NM"], "name_en": r.get("C1_NM_ENG"),
                     "gdp": None if (v := number(r["DT"])) is None else round(v * 1e6)} for r in load(self, file)]
        return {"vintage": f"GRDP {GRDP_YEAR} (current prices)", "year": GRDP_YEAR,
                "_files": [self.FILE, self.PROVINCES], "rows": rows(self.FILE), "provinces": rows(self.PROVINCES)}


class KosisLabour(Source):
    info = info(
        "kosis_labour", "Regional Employment Survey (지역별고용조사)", "Statistics Korea",
        "101/DT_1ES3A01S, 101/DT_1ES3A05S, 101/DT_1DA7004S", "Labour force, employed and unemployed residents of "
        "every si-gun-gu (counted where they live, thousands), and employed residents by industry group. Provinces "
        "without si-gun-gu rows (Sejong) take the Economically Active Population Survey's annual province figures.",
        ["Employment and unemployment", "Food (agriculture, forestry & fishing workers)"])
    FILE, FARM = f"labour_{LABOUR_PERIOD}.json", f"industry_{FARM_PERIOD}.json"
    PROVINCES = f"labour_provinces_{LABOUR_PERIOD[:4]}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "101", "DT_1ES3A01S", "H", LABOUR_PERIOD, force, itmId="T2+T3+T4", objL1="ALL")
        fetch_table(self, self.FARM, "101", "DT_1ES3A05S", "H", FARM_PERIOD, force, itmId="T3", objL1="ALL", objL2="00+01")
        fetch_table(self, self.PROVINCES, "101", "DT_1DA7004S", "Y", LABOUR_PERIOD[:4], force, itmId="T20+T30+T40",
                    objL1="ALL")

    def process(self):
        key = {"T2": "labour", "T3": "employed", "T4": "unemployed"}
        rows: dict[str, dict] = {}
        for r in load(self, self.FILE):
            v = number(r["DT"])
            rows.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"]})[key[r["ITM_ID"]]] = None if v is None else round(v * 1000)
        for r in load(self, self.FARM):
            if r["C2"] == "01":
                v = number(r["DT"])
                rows.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"]})["agriculture"] = None if v is None else round(v * 1000)
        provinces: dict[str, dict] = {}
        for r in load(self, self.PROVINCES):
            v = number(r["DT"])
            k = {"T20": "labour", "T30": "employed", "T40": "unemployed"}[r["ITM_ID"]]
            provinces.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"]})[k] = None if v is None else round(v * 1000)
        half = lambda p: f"{p[:4]} H{int(p[4:])}"
        return {"vintage": f"Regional Employment Survey {half(LABOUR_PERIOD)}; industry {half(FARM_PERIOD)}",
                "period": half(LABOUR_PERIOD), "farm_period": half(FARM_PERIOD),
                "_files": [self.FILE, self.FARM, self.PROVINCES], "rows": list(rows.values()),
                "provinces": list(provinces.values())}


class KosisEstablishments(Source):
    info = info(
        "kosis_establishments", "Establishment Labor Survey (사업체노동실태현황)", "Ministry of Employment and Labor",
        "118/DT_118N_SAUPM75, 118/DT_118N_SAUPM78", "Workers of all establishments by si-gun-gu and KSIC section "
        "(counted where they work). Excludes individual farm households and public administration.",
        ["Production, Science and Culture", "Jobs by industry"])
    TABLES = {"metros": ("DT_118N_SAUPM75", "15118ZONE2012_"), "provinces": ("DT_118N_SAUPM78", "2017zone_")}

    def fetch(self, force=False):
        industries = "+".join(f"INDUSTRY_11S{s}" for s in ["0", *SECTIONS])
        for part, (tbl, _) in self.TABLES.items():
            fetch_table(self, f"{part}_{EST_YEAR}.json", "118", tbl, "Y", str(EST_YEAR), force,
                        itmId="16118ED_9A", objL1="ALL", objL2=industries, objL3="15118SIZES_0700")

    def process(self):
        rows: dict[str, dict] = {}
        for part, (_, prefix) in self.TABLES.items():
            for r in load(self, f"{part}_{EST_YEAR}.json"):
                code = r["C1"].removeprefix(prefix)[-4:]  # statistics code: 2-digit province (+ 2-digit unit)
                sec = r["C2"].removeprefix("INDUSTRY_11S")
                rec = rows.setdefault(code, {"code": code, "name": r["C1_NM"], "total": None, "jobs": {}})
                v = number(r["DT"])
                v = None if v is None else round(v)
                if sec == "0":
                    rec["total"] = v
                else:
                    rec["jobs"][SECTIONS[sec][0]] = v
        return {"vintage": f"Establishment Labor Survey {EST_YEAR}", "year": EST_YEAR,
                "_files": [f"{p}_{EST_YEAR}.json" for p in self.TABLES], "rows": list(rows.values())}

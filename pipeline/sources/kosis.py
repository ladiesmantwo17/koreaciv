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
import re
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


# GRDP industries of the province table DT_1C91 (KSIC sections; M and N are also given separately from "MN0").
GDP_INDUSTRIES = {
    "A00": ("agriculture", "Agriculture, forestry & fishing"), "B00": ("mining", "Mining & quarrying"),
    "C00": ("manufacturing", "Manufacturing"), "D00": ("utilities", "Electricity, gas & steam"),
    "E00": ("waste", "Water, sewage & waste"), "F00": ("construction", "Construction"),
    "G00": ("trade", "Wholesale & retail trade"), "H00": ("transportation", "Transportation & storage"),
    "I00": ("accommodation", "Accommodation & food services"), "J00": ("information", "Information & communication"),
    "K00": ("finance", "Finance & insurance"), "L00": ("real_estate", "Real estate"),
    "M00": ("professional", "Professional, scientific & technical"),
    "N00": ("admin", "Business facilities & support services"),
    "O00": ("government", "Public administration & defence"), "P00": ("education", "Education"),
    "Q00": ("health", "Health & social work"), "R00": ("arts", "Arts, sports & recreation"),
    "S00": ("other", "Membership organisations, repair & other personal services"),
}


def number(s) -> float | None:
    """A KOSIS DT value as a float; None for the blanks and symbols KOSIS uses for missing cells ('-', 'x', '…')."""
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def fetch_table(src: Source, rel: str, org: str, tbl: str, prd_se: str, period: str, force: bool = False,
                end: str | None = None, **objs) -> None:
    """Download one KOSIS table slice (period, or period..end) to data/raw/<source>/<rel> (unless cached) and make sure
    it holds rows."""
    if (src.raw_dir / rel).exists() and not force:
        return
    params = {"method": "getList", "apiKey": env.get("KOSIS_API_KEY"), "format": "json", "jsonVD": "Y",
              "orgId": org, "tblId": tbl, "prdSe": prd_se, "startPrdDe": period, "endPrdDe": end or period, **objs}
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
        "province in total (used where a province has no si-gun-gu rows: Sejong) and by industry.",
        ["Gold (GRDP) of cities and provinces", "GDP by industry (Economy advisor, City View)"])
    FILE, PROVINCES = f"grdp_{GRDP_YEAR}.json", f"grdp_provinces_{GRDP_YEAR}.json"
    INDUSTRIES = f"grdp_industries_{GRDP_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "101", "DT_1C65_03E", "Y", str(GRDP_YEAR), force, itmId="Z10", objL1="ALL")
        fetch_table(self, self.PROVINCES, "101", "DT_1C91", "Y", str(GRDP_YEAR), force, itmId="T1", objL1="ALL", objL2="Z10")
        fetch_table(self, self.INDUSTRIES, "101", "DT_1C91", "Y", str(GRDP_YEAR), force, itmId="T1", objL1="ALL",
                    objL2="+".join(GDP_INDUSTRIES))

    def process(self):
        def rows(file):
            return [{"code": r["C1"], "name": r["C1_NM"], "name_en": r.get("C1_NM_ENG"),
                     "gdp": None if (v := number(r["DT"])) is None else round(v * 1e6)} for r in load(self, file)]
        industries: dict[str, dict] = {}
        for r in load(self, self.INDUSTRIES):
            v = number(r["DT"])
            industries.setdefault(r["C1"], {"code": r["C1"], "by": {}})["by"][GDP_INDUSTRIES[r["C2"]][0]] = \
                None if v is None else round(v * 1e6)
        return {"vintage": f"GRDP {GRDP_YEAR} (current prices)", "year": GRDP_YEAR,
                "_files": [self.FILE, self.PROVINCES, self.INDUSTRIES], "rows": rows(self.FILE),
                "provinces": rows(self.PROVINCES), "industries": list(industries.values()),
                "industry_labels": {k: label for k, label in GDP_INDUSTRIES.values()}}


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


# ---------------------------------------------------------------- si-gun-gu measures for lenses (Phase 3)

AGE_PERIOD = "202611"  # latest month of resident registration by age: the only table already on 2026 borders
BIRTHS_YEAR = 2025
WAGES_YEAR = 2023
FOREIGN_YEAR = 2024
CENSUS_YEAR = 2025


def _rows(src: Source, file: str, prefix: str = "") -> list[dict]:
    """KOSIS rows as {code, name, name_en, item, c2, c3, value}, with `prefix` stripped from region codes."""
    return [{"code": r["C1"].removeprefix(prefix), "name": r["C1_NM"], "name_en": r.get("C1_NM_ENG"),
             "item": r["ITM_ID"], "c2": r.get("C2"), "c3": r.get("C3"), "value": number(r["DT"])}
            for r in load(src, file)]


class KosisAge(Source):
    info = info(
        "kosis_age", "Resident registration population by single year of age (주민등록 1세별 인구)",
        "Ministry of the Interior and Safety", "101/DT_1B04006",
        f"Registered residents of every si-gun-gu by single year of age, all and women, {AGE_PERIOD[:4]}-"
        f"{AGE_PERIOD[4:]} (on today's borders).",
        ["Population density, median age, share aged 65+, regional extinction risk index"])
    FILES = {"T2": f"age_total_{AGE_PERIOD}.json", "T4": f"age_women_{AGE_PERIOD}.json"}  # two calls: each < 40k cells

    def fetch(self, force=False):
        for item, file in self.FILES.items():
            fetch_table(self, file, "101", "DT_1B04006", "M", AGE_PERIOD, force, itmId=item, objL1="ALL", objL2="ALL")

    def process(self):
        def age(name: str) -> int | None:  # "37세" → 37, "100세 이상" → 100, "계" → None
            digits = name.split("세")[0]
            return int(digits) if digits.isdigit() else None
        rows: dict[str, dict] = {}
        for item, file in self.FILES.items():
            for r in load(self, file):
                a = age(r["C2_NM"])
                if a is None:
                    continue
                rec = rows.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"], "name_en": r.get("C1_NM_ENG"),
                                               "all": [0] * 101, "women": [0] * 101})
                rec["all" if item == "T2" else "women"][a] = round(number(r["DT"]) or 0)
        return {"vintage": f"resident registration by age, {AGE_PERIOD[:4]}-{AGE_PERIOD[4:]}", "period": AGE_PERIOD,
                "_files": list(self.FILES.values()), "rows": list(rows.values())}


class KosisBirths(Source):
    info = info(
        "kosis_births", "Births and total fertility rate (인구동향조사)", "Statistics Korea", "101/DT_1B81A23",
        f"Live births and the total fertility rate of every si-gun-gu, {BIRTHS_YEAR}.", ["Fertility lens"])
    FILE = f"births_{BIRTHS_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "101", "DT_1B81A23", "Y", str(BIRTHS_YEAR), force, itmId="T1+T2", objL1="ALL")

    def process(self):
        rows: dict[str, dict] = {}
        for r in _rows(self, self.FILE):
            rows.setdefault(r["code"], {"code": r["code"], "name": r["name"]})["births" if r["item"] == "T1" else "tfr"] = r["value"]
        return {"vintage": f"vital statistics {BIRTHS_YEAR}", "year": BIRTHS_YEAR, "_files": [self.FILE], "rows": list(rows.values())}


class KosisWages(Source):
    info = info(
        "kosis_wages", "Year-end settlement of wage income by si-gun-gu (근로소득 연말정산, 주소지)",
        "National Tax Service", "133/DT_133001N_4215",
        f"Wage earners and their total taxable pay, by the si-gun-gu where they live, {WAGES_YEAR}.", ["Income lens"])
    FILE = f"wages_{WAGES_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "133", "DT_133001N_4215", "Y", str(WAGES_YEAR), force, itmId="T001+T002",
                    objL1="ALL", objL2="B02")

    def process(self):
        rows: dict[str, dict] = {}
        for r in _rows(self, self.FILE):
            rec = rows.setdefault(r["code"], {"code": r["code"], "name": r["name"]})
            if r["item"] == "T001":
                rec["earners"] = r["value"]
            else:
                rec["pay"] = None if r["value"] is None else round(r["value"] * 1e6)  # million won → won
        return {"vintage": f"wage income {WAGES_YEAR}", "year": WAGES_YEAR, "_files": [self.FILE], "rows": list(rows.values())}


class KosisForeign(Source):
    info = info(
        "kosis_foreign", "Foreign residents of local governments (지방자치단체 외국인주민현황)",
        "Ministry of the Interior and Safety", "110/TX_11025_A001_A",
        f"Foreign residents (foreign nationals, naturalised citizens and their children) and total population of "
        f"every si-gun-gu, {FOREIGN_YEAR}.", ["Foreign residents lens"])
    FILE = f"foreign_{FOREIGN_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "110", "TX_11025_A001_A", "Y", str(FOREIGN_YEAR), force, itmId="16110AAA0",
                    objL1="ALL", objL2="15110AA0AA+15110AA000", objL3="C001")

    def process(self):
        rows: dict[str, dict] = {}
        for r in _rows(self, self.FILE):
            r["code"] = re.sub(r"^.*HJG|A$", "", r["code"])  # "11101HJG31050", "1110HJG31320A" (Yeoju), "34390A" (Dangjin)
            rows.setdefault(r["code"], {"code": r["code"], "name": r["name"]})["total" if r["c2"] == "15110AA0AA" else "foreign"] = r["value"]
        return {"vintage": f"foreign residents {FOREIGN_YEAR}", "year": FOREIGN_YEAR, "_files": [self.FILE], "rows": list(rows.values())}


class KosisCensus(Source):
    info = info(
        "kosis_census", "Population and Housing Census (인구주택총조사)", "Statistics Korea",
        "101/DT_1PE2508, 101/DT_1PM2501",
        f"{CENSUS_YEAR} census by si-gun-gu: households by tenure (owner-occupied), and Korean nationals by "
        "educational attainment and age.", ["Homeownership and university graduates lenses"])
    HOUSING, EDUCATION = f"housing_{CENSUS_YEAR}.json", f"education_{CENSUS_YEAR}.json"
    UNDER_25 = ["010", "015", "020", "025"]  # 6–9, 10–14, 15–19, 20–24

    def fetch(self, force=False):
        fetch_table(self, self.HOUSING, "101", "DT_1PE2508", "F", str(CENSUS_YEAR), force, itmId="T10+T20",
                    objL1="ALL", objL2="0")
        fetch_table(self, self.EDUCATION, "101", "DT_1PM2501", "F", str(CENSUS_YEAR), force,
                    itmId="T10+T61+T70+T80", objL1="ALL", objL2="0", objL3="+".join(["000", *self.UNDER_25]))

    def process(self):
        rows: dict[str, dict] = {}

        def rec(r):
            return rows.setdefault(r["code"], {"code": r["code"], "name": r["name"], "households": None, "owners": None,
                                               "adults": 0.0, "graduates": 0.0, "_edu": 0})
        for r in _rows(self, self.HOUSING):
            rec(r)["households" if r["item"] == "T10" else "owners"] = r["value"]
        for r in _rows(self, self.EDUCATION):
            if r["value"] is None:
                continue
            x = rec(r)
            sign = 1 if r["c3"] == "000" else -1  # aged 25+ = all (6+) minus the under-25 groups
            if r["item"] == "T10":
                x["adults"] += sign * r["value"]
            else:  # graduated from a 4-year university, or in/through graduate school (which requires a degree)
                x["graduates"] += sign * r["value"]
            x["_edu"] += 1
        out = []
        for x in rows.values():
            if not x.pop("_edu"):
                x["adults"] = x["graduates"] = None
            out.append(x)
        return {"vintage": f"census {CENSUS_YEAR}", "year": CENSUS_YEAR, "_files": [self.HOUSING, self.EDUCATION], "rows": out}


# ---------------------------------------------------------------- City View citizens (Phase 4)

OCCUPATIONS = {  # DT_1ES3A31S (KSCO 8th, major groups as the survey publishes them) → citizens.json workforce key
    "05": "executive", "30": "clerk", "35": "service", "60": "farmer", "65": "maker", "90": "builder"}
SEJONG_OCCUPATIONS = {  # DT_1ES3B06J (the province table, KSCO major groups 1–9) folded the same way
    "1": "executive", "2": "executive", "3": "clerk", "4": "service", "5": "service", "6": "farmer", "7": "maker",
    "8": "maker", "9": "builder"}
COMMUTE_ITEMS = ["T000", "T101", "T102", "T103", "T104", "T105", "T106", "T107", "T108", "T109", "T110", "T111", "T120",
                 "T300"]
EDUCATION_ITEMS = ["T10", "T20", "T30", "T40", "T50", "T60", "T61", "T70", "T80", "T90"]
HOUSEHOLD_ITEMS = ["T1010", "T2021", "T3021", "T3031", "T3041", "T4011", "T5010", "T6010"]


class KosisCitizens(Source):
    info = info(
        "kosis_citizens", "Citizens of each si-gun-gu: occupation, commuting, education and households", "Statistics Korea",
        "101/DT_1ES3A31S, 101/DT_1ES3B06J, 101/DT_1PA2503, 101/DT_1PM2501, 101/DT_1JC1515",
        f"Employed residents by occupation (Regional Employment Survey, {LABOUR_PERIOD[:4]} H{int(LABOUR_PERIOD[4:])}); "
        f"commuters aged 12+ by means of transport, Korean nationals by educational attainment and age, and "
        f"households by type ({CENSUS_YEAR} census). Sejong, which has no si-gun-gu, takes its occupations from the "
        f"survey's province table. In the census tables '-' counts as 0; cells withheld for confidentiality ('X', "
        f"small counts) count as 0 too and are counted per row.",
        ["City View citizens"])
    OCCUPATION, COMMUTE = f"occupation_{LABOUR_PERIOD}.json", f"commute_{CENSUS_YEAR}.json"
    SEJONG = f"occupation_sejong_{LABOUR_PERIOD}.json"
    EDUCATION, HOUSEHOLDS = f"education_{CENSUS_YEAR}.json", f"households_{CENSUS_YEAR}.json"
    UNDER_25 = KosisCensus.UNDER_25

    def fetch(self, force=False):
        fetch_table(self, self.OCCUPATION, "101", "DT_1ES3A31S", "H", LABOUR_PERIOD, force, itmId="T1", objL1="ALL",
                    objL2="ALL")
        fetch_table(self, self.SEJONG, "101", "DT_1ES3B06J", "H", LABOUR_PERIOD, force, itmId="T1", objL1="2900",
                    objL2="+".join(SEJONG_OCCUPATIONS))
        fetch_table(self, self.COMMUTE, "101", "DT_1PA2503", "F", str(CENSUS_YEAR), force,
                    itmId="+".join(COMMUTE_ITEMS), objL1="ALL", objL2="0", objL3="000", objL4="1")
        fetch_table(self, self.EDUCATION, "101", "DT_1PM2501", "F", str(CENSUS_YEAR), force,
                    itmId="+".join(EDUCATION_ITEMS), objL1="ALL", objL2="0", objL3="+".join(["000", *self.UNDER_25]))
        fetch_table(self, self.HOUSEHOLDS, "101", "DT_1JC1515", "Y", str(CENSUS_YEAR), force,
                    itmId="+".join(HOUSEHOLD_ITEMS), objL1="ALL")

    def process(self):
        occ: dict[str, dict] = {}
        for file, groups in ((self.OCCUPATION, OCCUPATIONS), (self.SEJONG, SEJONG_OCCUPATIONS)):
            for r in load(self, file):
                if r["ITM_ID"] != "T1" or r["C2"] not in groups:
                    continue
                v = 0.0 if r["DT"] == "-" else number(r["DT"])  # '-': none in the sample
                x = occ.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"]})
                k = groups[r["C2"]]
                x[k] = None if v is None or (k in x and x[k] is None) else (x.get(k) or 0) + round(v * 1000)  # thousands
        census: dict[str, dict] = {}

        def cell(r, row):
            """A census value: '-' is 0; 'X' (withheld, a small count) is 0 and counted in the row's x_<row>."""
            x = census.setdefault(r["C1"], {"code": r["C1"], "name": r["C1_NM"]})
            x.setdefault(f"x_{row}", 0)
            if r["DT"] in ("-", "X"):
                x[f"x_{row}"] += r["DT"] == "X"
                return x, 0.0
            return x, number(r["DT"])
        for r in load(self, self.COMMUTE):
            x, v = cell(r, "commute")
            x[f"commute_{r['ITM_ID']}"] = v
        for r in load(self, self.EDUCATION):
            x, v = cell(r, "education")
            k = f"edu_{r['ITM_ID']}"
            if v is None or (k in x and x[k] is None):
                x[k] = None
                continue
            sign = 1 if r["C3"] == "000" else -1  # aged 25+ = all (6+) minus the under-25 groups
            x[k] = (x.get(k) or 0) + sign * v
        for r in load(self, self.HOUSEHOLDS):
            x, v = cell(r, "households")
            x[f"hh_{r['ITM_ID']}"] = v
        return {"vintage": f"Regional Employment Survey {LABOUR_PERIOD[:4]} H{int(LABOUR_PERIOD[4:])}; census {CENSUS_YEAR}",
                "occupation_period": f"{LABOUR_PERIOD[:4]} H{int(LABOUR_PERIOD[4:])}", "census_year": CENSUS_YEAR,
                "_files": [self.OCCUPATION, self.SEJONG, self.COMMUTE, self.EDUCATION, self.HOUSEHOLDS],
                "occupation": list(occ.values()), "census": list(census.values())}


# ------------------------------------------------------------------------------------------- Phase 5: map layers
TRANSPORT_YEAR = 2025  # airports and ports: the sum of the year's 12 monthly rows (the tables label months as "Y")
POWER_YEAR = 2025
PARKS_YEAR = 2025
DISASTER_YEARS = (2020, 2024)
POWER_TABLES = {  # KEPCO "plant changes" tables (capacity in kW per plant and unit, end of year) → fuel
    "nuclear": "TX_38803_A013", "steam": "TX_38803_A011", "gas": "TX_38803_A025", "hydro": "TX_38803_A010A"}


class KosisTransport(Source):
    info = info(
        "kosis_transport", "Airport traffic and ship arrivals by port", "Korea Airports Corporation; Ministry of "
        "Oceans and Fisheries", "381/DT_920005_B001, 146/DT_MLTM_1298",
        f"Flights, passengers and cargo (tonnes) by airport, and ship calls and gross tonnage of ships entering and "
        f"leaving each trade port, summed over the 12 months of {TRANSPORT_YEAR}. Port figures measure ships (GT), not "
        f"cargo.",
        ["Airports and ports on the map"])
    AIRPORTS, PORTS = f"airports_{TRANSPORT_YEAR}.json", f"ports_{TRANSPORT_YEAR}.json"

    def fetch(self, force=False):
        y = TRANSPORT_YEAR
        fetch_table(self, self.AIRPORTS, "381", "DT_920005_B001", "Y", f"{y}01", force, end=f"{y}12", itmId="ALL",
                    objL1="ALL", objL2="B01")
        fetch_table(self, self.PORTS, "146", "DT_MLTM_1298", "Y", f"{y}01", force, end=f"{y}12", itmId="ALL",
                    objL1="ALL", objL2="ALL", objL3="13102114670C.0001", objL4="13102114670D.0001")

    def process(self):
        airports: dict[str, dict] = {}
        months: dict[str, set] = {}
        key = {"운항": "flights", "여객": "passengers", "화물": "cargo_t"}
        for r in load(self, self.AIRPORTS):
            if r["C1_NM"] == "합계":
                continue
            a = airports.setdefault(r["C1_NM"], {"name_ko": r["C1_NM"], "flights": 0, "passengers": 0, "cargo_t": 0})
            a[key[r["ITM_NM"]]] += number(r["DT"]) or 0
            months.setdefault(r["C1_NM"], set()).add(r["PRD_DE"])
        ports: dict[str, dict] = {}
        for r in load(self, self.PORTS):
            if r["C1_NM"] in ("총계", "기타"):
                continue
            p = ports.setdefault(r["C1_NM"], {"name_ko": r["C1_NM"], "calls": 0, "gt": 0})
            p["calls" if r["ITM_NM"] == "척수" else "gt"] += number(r["DT"]) or 0  # entering + leaving
        for d in (airports, ports):
            for v in d.values():
                for k in v:
                    if k != "name_ko":
                        v[k] = round(v[k])
        return {"vintage": f"Airport statistics and ship arrivals, {TRANSPORT_YEAR} (12 months)", "year": TRANSPORT_YEAR,
                "airports": sorted(airports.values(), key=lambda a: -a["passengers"]),
                "airport_months": {k: len(v) for k, v in months.items()},
                "ports": sorted(ports.values(), key=lambda p: -p["gt"]), "_files": [self.AIRPORTS, self.PORTS]}


class KosisPower(Source):
    info = info(
        "kosis_power", "Power plants by capacity (발전소 증감추이)", "Korea Electric Power Corporation (KEPCO)",
        ", ".join(f"388/{t}" for t in POWER_TABLES.values()),
        f"Installed capacity (kW) of every nuclear, steam (coal and oil), combined-cycle and internal-combustion "
        f"(gas and diesel), and hydro and pumped-storage plant at the end of {POWER_YEAR}. Solar and wind farms are not "
        f"in these tables.",
        ["Power plants on the map", "Energy advisor"])

    def fetch(self, force=False):
        for fuel, tbl in POWER_TABLES.items():
            fetch_table(self, f"{fuel}_{POWER_YEAR}.json", "388", tbl, "Y", str(POWER_YEAR), force, itmId="ALL",
                        objL1="ALL")

    def process(self):
        plants = []
        for fuel, tbl in POWER_TABLES.items():
            rows = load(self, f"{fuel}_{POWER_YEAR}.json")
            # Rows are groups ("계통", "도서", "양수"…), plants and units ("고리" then "고리#1"…), nested by code
            # prefix. Keep plants: rows that are not units ('#') and have no non-unit row below them.
            codes = [(r["C1"], "#" in r["C1_NM"]) for r in rows]
            for r in rows:
                name = r["C1_NM"].strip()
                if "#" in name or name in ("합계", "계", "총계") or any(
                        c != r["C1"] and c.startswith(r["C1"]) and not unit for c, unit in codes):
                    continue
                kw = number(r["DT"])
                plants.append({"fuel": fuel, "name_ko": name, "mw": None if kw is None else round(kw / 1000, 1),
                               "units": sum(1 for u in rows if u["C1_NM"].startswith(name + "#") and (number(u["DT"]) or 0) > 0)})
        return {"vintage": f"KEPCO power plant capacity, end of {POWER_YEAR}", "year": POWER_YEAR, "plants": plants,
                "_files": [f"{f}_{POWER_YEAR}.json" for f in POWER_TABLES]}


class KosisParks(Source):
    info = info(
        "kosis_parks", "National park visitors (국립공원 탐방객)", "Korea National Park Service", "355/TX_35501_A042",
        f"Visitors to each national park in {PARKS_YEAR}.", ["National park wonders"])
    FILE = f"parks_{PARKS_YEAR}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "355", "TX_35501_A042", "Y", str(PARKS_YEAR), force, itmId="ALL", objL1="ALL")

    def process(self):
        parks = [{"name_ko": r["C1_NM"].strip(), "visits": None if number(r["DT"]) is None else round(number(r["DT"]))}
                 for r in load(self, self.FILE) if r["C1_NM"].strip() != "총계"]
        total = next((number(r["DT"]) for r in load(self, self.FILE) if r["C1_NM"].strip() == "총계"), None)
        return {"vintage": f"National park visitors {PARKS_YEAR}", "year": PARKS_YEAR, "parks": parks,
                "total": total, "_files": [self.FILE]}


class KosisDisasters(Source):
    info = info(
        "kosis_disasters", "Natural disaster damage by province (자연재해 피해현황)", "Ministry of the Interior and "
        "Safety", "101/DT_1YL202106E",
        f"Damage from natural disasters (typhoons, heavy rain, heavy snow, strong wind…) by province, "
        f"{DISASTER_YEARS[0]}–{DISASTER_YEARS[1]}, in thousand won (current prices).", ["Disasters in the Culture advisor"])
    FILE = f"disasters_{DISASTER_YEARS[0]}_{DISASTER_YEARS[1]}.json"

    def fetch(self, force=False):
        fetch_table(self, self.FILE, "101", "DT_1YL202106E", "Y", str(DISASTER_YEARS[0]), force,
                    end=str(DISASTER_YEARS[1]), itmId="ALL", objL1="ALL")

    def process(self):
        by: dict[str, dict] = {}
        for r in load(self, self.FILE):
            v = number(r["DT"])
            by.setdefault(r["C1_NM"].strip(), {})[r["PRD_DE"]] = None if v is None else round(v * 1000)  # won
        nation = by.pop("총계", {})
        return {"vintage": f"Natural disaster damage {DISASTER_YEARS[0]}–{DISASTER_YEARS[1]}", "years": list(DISASTER_YEARS),
                "provinces": by, "national": nation, "_files": [self.FILE]}

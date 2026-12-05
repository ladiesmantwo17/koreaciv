"""R-ONE (한국부동산원 부동산통계정보, Korea Real Estate Board): housing prices and rents.

* Median sale price and median monthly rent of all housing (주택종합), monthly survey: the nation, provinces and
  sub-regions only (no si-gun-gu), so they fill the province and whole-province city panels.
* Sale price index of all housing: down to si-gun-gu (on 2026 borders), for the change in prices over 5 years.

The API key (RONE_API_KEY in .env) is passed as the KEY query parameter; fetch.redact() masks it in logs and manifests.
"""

from __future__ import annotations

import json
import urllib.parse

from ..core import env
from ..core.source import Source, SourceInfo

DATA_URL = "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do"
PERIOD = "202610"  # latest month published (pinned)
INDEX_FROM = "202110"  # 5 years earlier: before the 2022 peak and the fall after it
TABLES = {  # file key → (statistics table id, period)
    "median_price": ("A_2024_00027", PERIOD),  # (월) 중위매매가격_주택종합, thousand won
    "median_rent": ("A_2024_00036", PERIOD),  # (월) 중위월세가격_주택종합, thousand won per month
    "index_now": ("A_2024_00016", PERIOD),  # (월) 매매가격지수_주택종합
    "index_then": ("A_2024_00016", INDEX_FROM),
}


def _rows(doc) -> list[dict] | None:
    """The data rows of an R-ONE response, or None for an error body ({"RESULT": {...}} or an empty table)."""
    if not isinstance(doc, dict) or len(doc) != 1:
        return None
    body = next(iter(doc.values()))
    if not (isinstance(body, list) and len(body) == 2 and isinstance(body[1], dict)):
        return None
    return body[1].get("row") or None


class Rone(Source):
    info = SourceInfo(
        id="rone",
        title="Housing price and rent statistics (전국주택가격동향조사)",
        publisher="Korea Real Estate Board (한국부동산원), R-ONE",
        homepage="https://www.reb.or.kr/r-one/",
        license="Korea Real Estate Board statistics may be reused with attribution. Attribution: source: 한국부동산원 "
        "R-ONE 부동산통계정보 (https://www.reb.or.kr/r-one/).",
        description=f"Monthly Housing Price Survey, all housing types: median sale price and median monthly rent by "
        f"province ({PERIOD[:4]}-{PERIOD[4:]}), and the sale price index by si-gun-gu ({INDEX_FROM[:4]}-"
        f"{INDEX_FROM[4:]} and {PERIOD[:4]}-{PERIOD[4:]}). R-ONE tables: "
        + ", ".join(sorted({t for t, _ in TABLES.values()})) + ".",
        used_for=["Home value and rent in province and city panels", "Home price change lens"],
    )

    def fetch(self, force=False):
        for key, (tbl, period) in TABLES.items():
            rel = f"{key}_{period}.json"
            if (self.raw_dir / rel).exists() and not force:
                continue
            params = {"KEY": env.get("RONE_API_KEY"), "Type": "json", "STATBL_ID": tbl, "DTACYCLE_CD": "MM",
                      "WRTTIME_IDTFR_ID": period, "pIndex": 1, "pSize": 1000}
            path = self.download(DATA_URL + "?" + urllib.parse.urlencode(params), rel, force=force)
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                doc = None
            if not _rows(doc):
                self.discard(rel)
                raise RuntimeError(f"R-ONE {tbl} {period}: {json.dumps(doc, ensure_ascii=False)[:200] if doc else 'not JSON'}")

    def process(self):
        tables = {key: _rows(json.loads((self.raw_dir / f"{key}_{period}.json").read_text(encoding="utf-8")))
                  for key, (_, period) in TABLES.items()}
        # Region names by id: a few rows of older months carry the id but no name (named in the current month).
        names = {r["CLS_ID"]: r["CLS_FULLNM"] for rows in tables.values() for r in rows if r.get("CLS_FULLNM")}
        out = {}
        for key, rows in tables.items():
            # "서울>강남지역>동남권>강남구" → ["서울", "강남지역", "동남권", "강남구"]
            out[key] = [{"path": names[r["CLS_ID"]].split(">"), "value": r["DTA_VAL"]} for r in rows if r["CLS_ID"] in names]
        return {"vintage": f"Korea Real Estate Board, Monthly Housing Price Survey {PERIOD[:4]}-{PERIOD[4:]}",
                "period": PERIOD, "index_from": INDEX_FROM, **out}

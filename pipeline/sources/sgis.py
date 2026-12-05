"""SGIS (Statistics Korea's statistical geographic information service): workers by KSIC industry per si-gun-gu.

The establishment census (전국사업체조사) through the SGIS OpenAPI `stats/company.json`, which answers any KSIC level
(section "C", division "C30", group "C261", class "H5292") for the si-gun-gu of one province per call. It feeds the
City View districts (build/districts.py), whose location quotients need industries finer than KOSIS's sections.

* One call per province and industry code; a call without `class_code` gives all industries (the quotient's base).
* `tot_worker` is the si-gun-gu's own count; "N/A" means withheld for confidentiality (kept as None). A si-gun-gu
  that is not in the answer has no establishment in that industry (0). `all_worker_cnt` is the province's total,
  withheld workers included (kept as `province_totals`, for national shares). Establishment counts (`corp_cnt`,
  `all_corp_cnt`) are kept too.
* Rows are on Statistics Korea codes; in Gyeonggi and the other provinces a city split into general districts
  (일반구) comes back as one row per district ("수원시 장안구"): the builder adds them into the city.

Login: SGIS_CONSUMER_KEY and SGIS_CONSUMER_SECRET (.env) buy a short-lived access token. The login request is made
here, not through download(), so it is never cached in data/raw nor written to a manifest; the token in the data
URLs is masked by fetch.redact() (accessToken=).
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from ..core import env
from ..core.source import Source, SourceInfo

API = "https://sgisapi.kostat.go.kr/OpenAPI3"
YEAR = 2024  # latest establishment census year in SGIS (pinned)
TOTAL = "all"  # file key of the all-industries call
# KSIC codes the City View districts use (build/districts.py CATALOG); every one is checked to return rows.
CODES = [
    "M70", "J582", "J62", "J63", "P853",  # research, software publishing, programming, information services, universities
    "K", "K6612", "K65",  # finance and insurance; securities brokerage; insurance
    "C", "B", "C30", "C261", "C21", "C19", "C24", "C311",  # manufacturing, mining; cars, chips, pharma, refining, metals, ships
    "H50", "H5292",  # water transport; water transport support (ports)
    "R90", "J59", "J60",  # creative arts; film and music; broadcasting
    "R91", "I55", "R9124",  # sports and recreation; accommodation; gambling (casinos)
    "H51", "H5293", "C313",  # air transport; air transport support; aircraft
    "O841", "O842", "O844", "O845",  # public administration without foreign affairs and defence (O843)
    "D35", "E36", "D351",  # electricity and gas; water supply; power generation
]


def _get(path: str, **q) -> dict:
    with urllib.request.urlopen(API + path + "?" + urllib.parse.urlencode(q), timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _login() -> str:
    doc = _get("/auth/authentication.json", consumer_key=env.get("SGIS_CONSUMER_KEY"),
               consumer_secret=env.get("SGIS_CONSUMER_SECRET"))
    token = (doc.get("result") or {}).get("accessToken")
    if not token:
        raise RuntimeError(f"SGIS login failed: {doc.get('errCd')} {doc.get('errMsg')} (check the SGIS keys in .env)")
    return token


def workers(value) -> int | None:
    """An SGIS count as an int; None when withheld ("N/A")."""
    s = str(value).replace(",", "")
    return int(s) if s.isdigit() else None


class Sgis(Source):
    info = SourceInfo(
        id="sgis",
        title="Census on Establishments by industry (전국사업체조사), via SGIS",
        publisher="Statistics Korea (통계청), SGIS OpenAPI",
        homepage="https://sgis.kostat.go.kr/developer/",
        license="Statistics Korea statistics may be reused with attribution (KOGL Type 1). Attribution: source: "
        "통계청 SGIS 통계지리정보서비스 (https://sgis.kostat.go.kr/).",
        description=f"Workers of all establishments by si-gun-gu and KSIC industry, {YEAR} (counted where they work). "
        f"Industry codes: {', '.join(CODES)}, and all industries.",
        used_for=["City View districts (industry specialisation)"],
    )

    def fetch(self, force=False):
        token = None
        provinces = None
        for key in ["provinces", TOTAL, *CODES]:
            for prov in ([None] if key == "provinces" else provinces):
                rel = "provinces.json" if prov is None else f"{key}/{prov}.json"
                if (self.raw_dir / rel).exists() and not force:
                    continue
                for attempt in range(3):
                    token = token or _login()
                    q = {"accessToken": token, "year": YEAR, "low_search": 1}
                    if prov:
                        q["adm_cd"] = prov
                    if key not in ("provinces", TOTAL):
                        q["class_code"] = key
                    path = self.download(f"{API}/stats/company.json?{urllib.parse.urlencode(q)}", rel, force=True)
                    doc = json.loads(path.read_text(encoding="utf-8"))
                    if doc.get("errCd") == 0:
                        break
                    self.discard(rel)
                    if doc.get("errCd") != -401 or attempt == 2:  # -401: token expired or not active yet
                        raise RuntimeError(f"SGIS {key} {prov}: {doc.get('errCd')} {doc.get('errMsg')}")
                    token = None
                    time.sleep(2)
            if key == "provinces":
                rows = json.loads((self.raw_dir / "provinces.json").read_text(encoding="utf-8"))["result"]
                provinces = [r["adm_cd"] for r in rows]
            elif key != TOTAL and not any(
                    json.loads((self.raw_dir / f"{key}/{p}.json").read_text(encoding="utf-8")).get("result")
                    for p in provinces):
                raise RuntimeError(f"SGIS {key}: no rows in any province ({YEAR}): not a KSIC code of that year?")

    def process(self):
        provinces = [r["adm_cd"] for r in json.loads((self.raw_dir / "provinces.json").read_text(encoding="utf-8"))["result"]]
        names, files, out, prov_totals, est, prov_est = {}, ["provinces.json"], {}, {}, {}, {}
        for key in [TOTAL, *CODES]:
            vals = out[key] = {}
            tots = prov_totals[key] = {}
            ests = est[key] = {}
            ptots = prov_est[key] = {}
            for p in provinces:
                rel = f"{key}/{p}.json"
                files.append(rel)
                for r in json.loads((self.raw_dir / rel).read_text(encoding="utf-8")).get("result") or []:
                    names[r["adm_cd"]] = r["adm_nm"]
                    vals[r["adm_cd"]] = workers(r["tot_worker"])
                    ests[r["adm_cd"]] = workers(r["corp_cnt"])
                    tots[p] = workers(r["all_worker_cnt"])  # the province's total, withheld workers included
                    ptots[p] = workers(r["all_corp_cnt"])
        return {"vintage": f"Census on Establishments {YEAR} (SGIS)", "year": YEAR, "codes": CODES,
                "names": names, "workers": out, "province_totals": prov_totals,
                "establishments": est, "province_establishments": prov_est, "_files": files}

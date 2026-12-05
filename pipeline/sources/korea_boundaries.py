import re

from ..core.geo import geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

VERSION = "ver20261001"
# Pinned to a commit-independent path that never changes once published (each version is its own folder).
URL = f"https://raw.githubusercontent.com/vuski/admdongkor/master/{VERSION}/HangJeongDong_{VERSION}.geojson"
FILE = f"HangJeongDong_{VERSION}.geojson"


class KoreaBoundaries(Source):
    info = SourceInfo(
        id="korea_boundaries",
        title="Administrative-dong boundaries (행정동 경계)",
        publisher="Statistics Korea SGIS, processed by vuski/admdongkor",
        homepage="https://github.com/vuski/admdongkor",
        license="KOGL Type 1 (SGIS) and CC BY 4.0 (admdongkor). Attribution: derived from administrative-dong "
        "boundaries released by Statistics Korea SGIS (https://sgis.kostat.go.kr) under KOGL Type 1, modified by "
        "vuski/admdongkor (https://github.com/vuski/admdongkor), distributed under CC BY 4.0.",
        description="Outlines of every administrative dong (eup/myeon/dong), each tagged with its province (si-do) and "
        "si-gun-gu codes. Used to decide which province and si-gun-gu each hex belongs to.",
        used_for=["Map: land vs. water", "Province borders", "Si-gun-gu lookup for lenses"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force)

    def process(self):
        dongs, units = [], {}
        for f in load_geojson(self.raw_dir / FILE):
            p = f["properties"]
            unit, name = unit_of(p["sgg"], p["sggnm"])
            units.setdefault(unit, (name, p["sido"]))
            rings = [[(round(x, 5), round(y, 5)) for x, y in r] for r in geojson_rings(f["geometry"])]
            dongs.append({"code": p["adm_cd2"], "sido": p["sido"], "unit": unit, "rings": rings})
        missing = sorted({d["sido"] for d in dongs} - PROVINCES.keys())
        if missing:
            raise ValueError(f"provinces without an English name in PROVINCES: {missing}")
        states = [{"fips": c, "abbr": a, "name": n, "name_ko": ko} for c, (a, n, ko) in PROVINCES.items()]
        counties = [{"geoid": u, "name": n, "state_fips": s} for u, (n, s) in sorted(units.items())]
        print(f"    {len(dongs)} dongs, {len(counties)} si-gun-gu units, {len(states)} provinces")
        return {"vintage": f"admdongkor {VERSION}", "_files": [FILE], "states": states, "counties": counties, "dongs": dongs}


# Province code → (abbr, English name from KOSIS C1_NM_ENG, shortened where KOSIS spells out "-do", Korean name).
PROVINCES = {
    "11": ("SEL", "Seoul", "서울특별시"),
    "12": ("JNG", "Jeonnam-Gwangju", "전남광주통합특별시"),
    "26": ("BSN", "Busan", "부산광역시"),
    "27": ("DGU", "Daegu", "대구광역시"),
    "28": ("ICN", "Incheon", "인천광역시"),
    "30": ("DJN", "Daejeon", "대전광역시"),
    "31": ("USN", "Ulsan", "울산광역시"),
    "36": ("SJG", "Sejong", "세종특별자치시"),
    "41": ("GGI", "Gyeonggi", "경기도"),
    "43": ("CBK", "Chungbuk", "충청북도"),
    "44": ("CNM", "Chungnam", "충청남도"),
    "47": ("GBK", "Gyeongbuk", "경상북도"),
    "48": ("GNM", "Gyeongnam", "경상남도"),
    "50": ("JJU", "Jeju", "제주특별자치도"),
    "51": ("GWN", "Gangwon", "강원특별자치도"),
    "52": ("JBK", "Jeonbuk", "전북특별자치도"),
}

_GENERAL_GU = re.compile(r"(.+?시)(.+구)")


def unit_of(sgg: str, sggnm: str) -> tuple[str, str]:
    """The si-gun-gu unit a boundary's sgg belongs to. A general district (일반구, e.g. 41111 수원시장안구) has no
    statistics of its own in most KOSIS tables, so it folds into its parent city (41110 수원시); autonomous districts
    (자치구, e.g. 28185 연수구) keep their own code. Matched on the name, as codes alone can't tell the two apart."""
    m = _GENERAL_GU.fullmatch(sggnm)
    return (sgg[:4] + "0", m.group(1)) if m else (sgg, sggnm)

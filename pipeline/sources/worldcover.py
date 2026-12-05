"""ESA WorldCover 2021 land cover (10 m), mosaicked over South Korea and resampled to a 1/400° grid."""

from ..core.source import Source, SourceInfo

# 3°×3° tiles named by their south-west corner. Together they cover South Korea, from Baengnyeong-do and Gageo-do
# in the west to Dokdo in the east and Marado in the south.
TILES = ["N33E123", "N33E126", "N33E129", "N36E123", "N36E126", "N36E129"]
BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"
LAT, LON = (32.4, 39.4), (123.6, 132.6)  # the map window (same as the etopo source)
PER_DEG = 400  # output cells per degree (~0.28 km N-S, ~0.22 km E-W); read from the tiles' overviews

# WorldCover class → one character, so the interim stores each raster row as a short string.
LEGEND = {0: ".", 10: "t", 20: "s", 30: "g", 40: "c", 50: "b", 60: "r", 70: "i", 80: "w", 90: "h", 95: "m", 100: "l"}
CLASSES = {
    10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up", 60: "Bare / sparse vegetation",
    70: "Snow and ice", 80: "Permanent water bodies", 90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen",
}


def tile_file(tile: str) -> str:
    return f"ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"


class WorldCover(Source):
    info = SourceInfo(
        id="worldcover",
        title="ESA WorldCover 2021 (10 m land cover)",
        publisher="European Space Agency",
        homepage="https://esa-worldcover.org/",
        license="CC BY 4.0. Attribution: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data "
        "(2021) processed by ESA WorldCover consortium.",
        description="Global land cover from Sentinel-1 and Sentinel-2 imagery, 11 classes. Read here on a ~250 m grid "
        "and sampled inside each hex to find its dominant cover and the share of forest, cropland, built-up land and "
        "so on. WorldCover does not split forest into types or tell pasture from grassland, and rice paddies count "
        "as cropland.",
        used_for=["Land cover (forest, cropland, grassland, wetland, urban)", "Land-cover shares per hex and province"],
    )

    def fetch(self, force=False):
        for t in TILES:
            self.download(f"{BASE}/{tile_file(t)}", tile_file(t), force=force, expect_binary=True)

    def process(self):
        import numpy as np
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.windows import from_bounds

        ncols, nrows = round((LON[1] - LON[0]) * PER_DEG), round((LAT[1] - LAT[0]) * PER_DEG)
        grid = np.zeros((nrows, ncols), dtype=np.uint8)
        for t in TILES:
            lat0, lon0 = int(t[1:3]), int(t[4:7])
            # The part of the map window this tile covers, in output-grid cells.
            w, e = max(lon0, LON[0]), min(lon0 + 3, LON[1])
            s, n = max(lat0, LAT[0]), min(lat0 + 3, LAT[1])
            c0, c1 = round((w - LON[0]) * PER_DEG), round((e - LON[0]) * PER_DEG)
            r0, r1 = round((LAT[1] - n) * PER_DEG), round((LAT[1] - s) * PER_DEG)
            with rasterio.open(self.raw_dir / tile_file(t)) as src:
                win = from_bounds(w, s, e, n, src.transform)
                # Nearest neighbour keeps class codes intact (an average of codes would be meaningless).
                grid[r0:r1, c0:c1] = src.read(1, window=win, out_shape=(r1 - r0, c1 - c0), resampling=Resampling.nearest)
            print(f"    {t}: {c1 - c0}×{r1 - r0} cells")
        lut = {code: ch for code, ch in LEGEND.items()}
        unknown = sorted(set(np.unique(grid).tolist()) - lut.keys())
        if unknown:
            raise ValueError(f"unexpected WorldCover classes {unknown}")
        chars = np.array([ord(lut.get(v, ".")) for v in range(256)], dtype=np.uint8)
        rows = [bytes(chars[row]).decode("ascii") for row in grid]
        return {
            "vintage": "ESA WorldCover 2021 v200",
            "_files": [tile_file(t) for t in TILES],
            "lon0": LON[0], "lat0": LAT[1], "per_deg": PER_DEG,  # row 0 is the northern edge
            "cols": ncols,
            "legend": {ch: code for code, ch in LEGEND.items()},
            "classes": CLASSES,
            "rows": rows,
        }

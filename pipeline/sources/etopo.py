from ..core.source import Source, SourceInfo

# ETOPO 2022 (15 arc-second) GeoTIFF tile N45E120 (30-45°N, 120-135°E) from NOAA NCEI, which covers all of Korea.
# Read every STRIDE-th point (30 arc-seconds, ~0.9 km × 0.7 km: about 80 samples per 5 km hex) inside a window that
# covers the whole map rectangle (South Korea plus the margin into North Korea, Japan and the seas).
STRIDE = 2
LAT, LON = (32.4, 39.4), (123.6, 132.6)
TILE = "ETOPO_2022_v1_15s_N45E120_surface.tif"
URL = f"https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/15s/15s_surface_elev_gtif/{TILE}"


class Etopo(Source):
    info = SourceInfo(
        id="etopo",
        title="ETOPO 2022 global relief model (15 arc-second)",
        publisher="NOAA National Centers for Environmental Information",
        homepage="https://www.ncei.noaa.gov/products/etopo-global-relief-model",
        license="Public domain (U.S. Government work)",
        description="Land elevation and ocean depth, read every ~0.9 km. Each hex's relief (flat, hills, mountains, "
        "peaks) comes from the mean and roughness (standard deviation) of the land samples inside it.",
        used_for=["Relief (hills, mountains)", "Hill-shading", "Ocean depth"],
    )

    def fetch(self, force=False):
        self.download(URL, TILE, force=force, expect_binary=True)

    def process(self):
        import rasterio
        from rasterio.windows import from_bounds

        lat, lon, alt = [], [], []
        with rasterio.open(self.raw_dir / TILE) as src:
            win = from_bounds(LON[0], LAT[0], LON[1], LAT[1], src.transform).round_offsets().round_lengths()
            z = src.read(1, window=win)[::STRIDE, ::STRIDE]
            t = src.window_transform(win)
            nodata = src.nodata
        for r in range(z.shape[0]):
            la = round(t.f + (r * STRIDE + 0.5) * t.e, 4)  # pixel centres
            for c in range(z.shape[1]):
                v = z[r, c]
                if nodata is not None and v == nodata:
                    continue
                lat.append(la)
                lon.append(round(t.c + (c * STRIDE + 0.5) * t.a, 4))
                alt.append(int(round(float(v))))
        print(f"    {len(alt)} elevation samples ({z.shape[1]}×{z.shape[0]})")
        return {
            "vintage": "ETOPO 2022, 15 arc-second, read every 30 arc-seconds",
            "_files": [TILE],
            "lat": lat,
            "lon": lon,
            "alt": alt,
        }

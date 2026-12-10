# koreaciv: South Korea as a strategy game, built from real data

**대한민국을 전략 게임 지도처럼 그린 시각화입니다.** 육각형 지형, 산출량 배너가 달린 도시, 렌즈와 자원까지 모두
공공 데이터(KOSIS, SGIS, 한국부동산원, ESA WorldCover, NOAA)로 만들었습니다.

**Live:** [한국어](https://ladiesmantwo17.github.io/koreaciv/koreaciv-ko/) ·
[English](https://ladiesmantwo17.github.io/koreaciv/koreaciv-en/)

koreaciv is a Korean adaptation of Andrej Karpathy's [usaciv](https://karpathy.ai/usaciv) (MIT), made for learning
and fun.

![South Korea drawn as a 4X strategy map: hex terrain, province names and city banners with yields](docs/images/hero.png)

A visualizer (not a game) that draws the **real** South Korea like a turn-based strategy map. Hex terrain comes from
elevation and land-cover data. Cities have yield banners built from GRDP and job counts. Resources are real power
plants. Roads, railways, ports, airports and wonders sit on the tiles. There are lenses, a City View with citizens and
districts, and a council of Advisors for slicing the data. Every number traces back to a public source in the in-app
**Almanac**.

It is a static site: plain ES modules and Canvas 2D, with no framework, no npm and no build step. The data is built by
a small Python pipeline that uses the standard library, plus rasterio and numpy for the elevation and land-cover
rasters.

![The extinction-risk lens: every hex coloured by the regional extinction risk index](docs/images/lens-extinction.png)

## What's in it

- **The map.** 5 km hexes over South Korea: forest, farmland, hills, mountains, wetland and cities. North Korea and
  Japan are drawn as fogged foreign land; statistics cover South Korea only. All art is drawn in code.
- **Yields.** The top bar and the city banners show Food, Production, Gold, Science and Culture. Gold is GRDP. The
  others are job counts by industry. Click a yield for a report with leaderboards.
- **Cities and provinces.** 85 cities and 16 provinces (Gwangju and Jeonnam are merged into one province, as in the
  source data). Si-gun-gu (230 units) drive the lenses.
- **Tile improvements.** Expressways, major roads and railways, the principal ports (ranked by ship gross tonnage) and
  the busiest airports. Turn them on and off from the **Map** menu.
- **Resources and wonders.** 46 power plants (87.8 GW, nuclear, coal, gas and hydro) placed from Wikidata, 22
  national parks and 17 World Heritage sites.
- **Lenses.** 16 lenses: density, growth, median age, ageing, extinction risk, fertility, foreign residents, wages,
  GRDP per person, unemployment, homeownership, home-price change, university graduates, forest, farmland and
  developed land. The legend is a histogram you can brush, and it states the caveats.
- **City View.** Click a city:
  - Its **citizens** appear as rows of little figures by occupation, age, commute, education and household type.
  - Its **districts** come from real industry specialisation (SGIS establishment census, location quotients), with a
    city-type badge.
  - Seoul and the other metropolitan cities get a tile map with one hex per gu.
- **Advisors.** Docked dashboards for Economy, People, Prosperity & Housing, Energy, Commerce, Culture, Knowledge and
  Land, each linked both ways with the map. The **Explorer** turns any column of provinces, cities or si-gun-gu into
  a table and a scatter plot, and highlights your selection on the map.
- **Two languages.** An English site and a Korean site, built from one codebase.
- **Sharing and navigation.** Every view has a link (the URL hash holds it). Search with `/`; press `?` for keyboard
  help. Works on phones.

## Quick start

You need [uv](https://docs.astral.sh/uv/), which fetches a suitable Python for you (3.11+).

```bash
uv run python -m pipeline serve        # http://127.0.0.1:8765
```

The built data (`web/data/`) is included, so that is all it takes to run it. Locally, `?lang=ko` or `?lang=en` picks
the language.

To make the deploy packages:

```bash
uv run python -m pipeline package      # → koreaciv-en.zip and koreaciv-ko.zip, and dist/
```

`dist/` holds `koreaciv-en/`, `koreaciv-ko/` and an `index.html` that links to both; GitHub Pages serves it (see
`.github/workflows/pages.yml`). Each site is `web/` without the dev pages, plus `koreaciv-source.zip` (this project
minus downloads and caches), which the in-app help links to. The code is written in English; the Korean site looks
every text up in one table, `web/i18n/ko.json` ({English: Korean}), and `tests/test_i18n.py` fails on any text without
a Korean entry. If you publish your own copy, set `SITE_URL` in `pipeline/package.py` (the social-card tags) and in
`web/js/app/share.js` (printed on share images).

To rebuild the data from the original publishers you need API keys. Copy `.env.example` to `.env` and fill in your
KOSIS, R-ONE and SGIS keys; `.env` is never committed or packaged. Then:

```bash
uv run python -m pipeline all          # download (cached) → process → build web/data/*.json → check
```

## How it works

```
pipeline/
  core/       shared plumbing: cached downloads with a provenance manifest (fetch.py), the Source base class,
              projection (geo.py), hex grid (hexgrid.py), atomic JSON IO (store.py)
  sources/    one module per data source: fetch() raw files, process() → data/interim/<id>.json
  build/      builders that put the sources onto the hex map → web/data/*.json
  check.py    validates web/data against docs/DATA_CONTRACTS.md and prints a data-quality report
  package.py  the two single-language sites and their zips
tests/        unittest suite (standard library only)
web/
  js/         main.js (app shell), camera, hex grid (mirrors pipeline/core/hexgrid.py),
              render/ (map layers, banners, off-screen snapshots) and render/art/ (all the tile art),
              ui/ (panels, lenses, Almanac, minimap), app/ (app API, search, sharing, URL state),
              ext/ (extensions: City View, Advisors, map layers)
  data/       the generated JSON the browser loads
  i18n/       ko.json, the Korean translation table
  dev/        the art gallery
docs/         DATA_CONTRACTS.md: the shape of every web/data file, shared by pipeline and browser
```

The flow is always **source → interim → builder → web/data**:

- **Sources** know nothing about hexes or the UI. Each one turns a publisher's files into tidy JSON.
- **Builders** put that data onto the shared hex grid (an Albers equal-area projection). They declare `REQUIRES` and
  `PRODUCES`, run in dependency order and are skipped when they are up to date.
- **`catalog`** writes `sources.json` from the source registry and the download manifests (URL, sha256, size and date
  of every file). That is the Almanac's bibliography.
- **`check`** is the gate: every line is PASS, NOTE, WARN or FAIL, and any FAIL exits 1.

### Commands

```bash
uv run python -m pipeline list                        # sources and builders (in build order)
uv run python -m pipeline fetch [source …]            # download raw files (cached; --force re-downloads)
uv run python -m pipeline process [source …]          # raw → data/interim/<source>.json
uv run python -m pipeline build [builder …]           # interim → web/data; up-to-date builders are skipped
uv run python -m pipeline build --force               # rebuild everything
uv run python -m pipeline check                       # validate web/data + data-quality report (exit 1 on FAIL)
uv run python -m pipeline all [--offline]             # fetch + process + build + check
uv run python -m pipeline serve [--port 8765]         # serve web/
uv run python -m pipeline package                     # the two sites, with the source inside
uv run python -m unittest discover -s tests           # tests
```

## Data sources

22 sources. The Almanac (open it from the top bar) lists the exact files, URLs, checksums and caveats.

| Source | Publisher | Used for |
|---|---|---|
| Resident registration population; population by single year of age | Ministry of the Interior and Safety (via KOSIS) | Population, growth, density, median age, ageing, extinction risk |
| Births and total fertility rate | Statistics Korea (via KOSIS) | Fertility lens |
| Population and Housing Census | Statistics Korea (via KOSIS) | Homeownership and university graduates |
| Citizens of each si-gun-gu (occupation, commuting, education, households) | Statistics Korea (via KOSIS) | City View citizens |
| Gross regional domestic product (GRDP) | Statistics Korea (via KOSIS) | Gold yield, GDP by industry |
| Regional Employment Survey | Statistics Korea (via KOSIS) | Employment, unemployment, Food yield |
| Establishment Labor Survey | Ministry of Employment and Labor (via KOSIS) | Production, Science and Culture yields |
| Foreign residents of local governments | Ministry of the Interior and Safety (via KOSIS) | Foreign residents lens |
| Year-end settlement of wage income | National Tax Service (via KOSIS) | Wages lens |
| Natural disaster damage by province | Ministry of the Interior and Safety (via KOSIS) | Disasters (Culture advisor) |
| National park visitors | Korea National Park Service (via KOSIS) | National park wonders |
| Power plants by capacity | KEPCO (via KOSIS) | Power plants, Energy advisor |
| Airport traffic; ship arrivals by port | Korea Airports Corporation; Ministry of Oceans and Fisheries (via KOSIS) | Airports and ports |
| Housing price and rent statistics (R-ONE) | Korea Real Estate Board | Home prices, rents, home-price change lens |
| Census on Establishments, via SGIS | Statistics Korea | City View districts |
| Administrative-dong boundaries | Statistics Korea SGIS, processed by vuski/admdongkor | Land vs. water, province borders, si-gun-gu lookup |
| ESA WorldCover 2021 | European Space Agency | Land cover |
| ETOPO 2022 | NOAA NCEI | Relief, hill-shading, ocean depth |
| Natural Earth 1:10m | Natural Earth | Foreign land, lakes, rivers, roads, railways |
| Wikidata, queried through QLever | Wikimedia Foundation; University of Freiburg | Locations of plants, ports, airports, parks and World Heritage sites |

### Reading the map honestly

- **Yields are names given to real figures.** Gold is GRDP. Food, Production, Science and Culture are job counts by
  industry.
- **Positions are schematic.** Each hex is about 65 km² and shows the place it covers. District plaques show what a
  city specialises in, not where those jobs are.
- **Missing data stays missing:** it is null, never 0. Where a publisher withholds a figure, the map says so. Fields
  with no Korean source are left out rather than shown empty.
- **Selections are rules, not opinions.** Wonders and resources are picked by rules published inside the data files
  and shown in the app.

### Credits and terms

The code is MIT-licensed (see [LICENSE](LICENSE)), as is the usaciv code it is adapted from. That licence covers the
code only, not the data. KOSIS, SGIS and R-ONE statistics are used under their publishers' reuse terms (KOGL Type 1
where stated); the boundaries are CC BY 4.0 (vuski/admdongkor); ESA WorldCover is CC BY 4.0; ETOPO and Natural Earth
are public domain; Wikidata is CC0. The Almanac gives each source's exact terms.

The look is inspired by turn-based 4X strategy games, but every glyph, icon and texture here is original and drawn in
code. This project is not affiliated with or endorsed by any game publisher.

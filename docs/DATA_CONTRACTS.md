# Data contracts (v2)

> **koreaciv:** `fips`/`geoid` keep their US key names but hold Korean codes: `fips` is the 2-digit si-do code and
> `geoid` the 5-digit si-gun-gu code shared by SGIS boundaries and KOSIS tables (MOIS codes). WorldCover replaces NLCD:
> forest is one class (id 3) and there is no pasture (id 6). Sections below that still describe US data are rewritten
> as each file is rebuilt for Korea.

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Change a contract here first, then on
both sides. All coordinates are **map km**: Albers equal-area, origin top-left, y **down** (see `pipeline/core/geo.py`).
Per-cell arrays have length `grid.cols * grid.rows`, with index `row * cols + col` (pointy-top, odd-r layout, see
`pipeline/core/hexgrid.py` ⇄ `web/js/hex.js`). `null` always means "no data". Never write `0` as a stand-in for "unknown".

## Pipeline conventions

* **Sources** (`pipeline/sources/*.py`) are discovered automatically: any `Source` subclass with `info = SourceInfo(...)`.
  `process()` returns a dict. It may include `"vintage"` (str) and `"_files"` (list of raw-file paths relative to
  `data/raw/<id>/` that this processing actually used; the Almanac cites only those).
* **Builders** (`pipeline/build/*.py`) are discovered automatically: a module with `REQUIRES`, `PRODUCES` and `build()`.
  They run in dependency order. Interims made by builders start with `_`. Helpers without `build()` (e.g. `yields.py`) are fine.
* The **`_world` interim** (made by `world`) holds: `grid`, `projection` (`MapProjection` kwargs), `owner`, `county`,
  `county_samples` (7 county indices per US cell, `[]` for other cells; sample 0 = centre), `states` (fips list, same order as
  world.json states), `counties` (geoid list), `water`, `cover`, `pct` (same as world.json). Builders that need to know whether a
  cell is land must use `owner[cell] >= 0`.
* Python is **standard library only**. Downloads go through `Source.download()` (or `Source.download_prefix()` for the
  leading block of a big sorted file), which cache them and record provenance in `data/raw/<id>/manifest.json`;
  `Source.discard(rel_path)` forgets a cached file that turned out to be bad. All three wrap `core.fetch`.
* Under `--offline` (`core.fetch.OFFLINE`, `Source.offline`) sources skip discovery requests and use the newest complete
  cached data; a download of a file that is not cached raises `OfflineError`.
* **Builder checks.** Any module in `pipeline/build/` may define `check(web_dir: Path) -> list[(level, message)]`, level one
  of `PASS`, `NOTE`, `WARN`, `FAIL`. `pipeline check` discovers and runs them after its own checks (section "builder
  checks", each line prefixed with the module name), so a new builder never edits `pipeline/check.py`. Rules: read only
  `web_dir` (tests point it at a tiny synthetic dataset); report a **missing output as a NOTE** (never WARN/FAIL: the unit
  tests run every discovered check against a dataset without your files); a check that raises is reported as a FAIL.
  Validate your file's shape against this document (keys, types, null rules, cell ranges against world.json) and add a
  short data-quality summary (counts, coverage) as PASS/NOTE lines.
* **ACS interims.** `acs_1yr` keeps every estimate line (`<TABLE>_<line>`, e.g. `C24010_007`) of its tables for the nation
  (`geos["0100000US"]`), the states (`geos["0400000USss"]`) and every CBSA (`cbsa["<5-digit code>"]`): `b01003 c24030 b19025
  b19013 b25064 b25077 b23025` plus, for citizens, `c24010` (occupation; male lines 002-037, female = male + 36), `b01001`
  (age; male 003-025, female = male + 24), `b01002` (median age), `c08301` (commute), `c15003` (education 25+) and `b05002`
  (place of birth). Sexes are **not** summed in the interim: builders add male + female lines. Census leaves some small
  CBSAs out of a table entirely (C24010 has 520 of 536 CBSAs, C08301 525, B05002 535): the CBSA's record then simply lacks
  those keys (treat as null). `acs_5yr` (`geos["0500000USsscc"]`, counties) adds `b21001` (veterans: `B21001_001` civilian
  population 18+, `_002` veterans) and `b23025` (`B23025_001` population 16+, `_006` in the armed forces, by residence).

## world.json

```jsonc
{
  "version": 2,
  "grid": {"radius": 5, "cols": 89, "rows": 99},
  "width": 760.2, "height": 735.4, "margin": 60,
  "projection": {"min_x": ..., "max_y": ..., "margin": 60, "lat1": 34, "lat2": 38, "lat0": 36, "lon0": 127.5},
                     // MapProjection kwargs (pipeline/core/geo.py); the browser derives lon/lat from it
  "owner":  [int],   // -1 water, -2 foreign land (North Korea, Japan), >=0 index into states (provinces)
  "county": [int],   // index into counties, -1 if none
  "elev":   [int],   // metres. Land: mean of land samples only. Water: mean of the hex's ETOPO samples below sea
                     // level (its depth, <= 0); lakes: min(mean, 0); -4000 where ETOPO has no samples
  "elev_max": [int], // optional: metres, the highest land sample in the hex (0 for water); the art uses it for snow
  "water":  [int],   // 0 land, 1 ocean, 2 coast (next to land or shallower than 200 m), 3 lake
  "relief": [int],   // 0 flat, 1 hills, 2 mountains, 3 peaks (alpine). 0 for water. A hex whose lower 60% of land
                     // samples is flat lowland (spread < 60 m, under 400 m) is eased one class (valley floors)
  "cover":  [int],   // land-cover id (see tables.cover). 0 = unknown/none (water, foreign land outside NLCD)
  "pct": {           // share of the cell's land samples, 0..100 ints (US cells; 0 elsewhere)
    "forest": [int], "crop": [int], "pasture": [int], "grass": [int], "shrub": [int],
    "wetland": [int], "developed": [int]
  },
  "tables": {
    "water":  [{"id": 0, "name": "Land"}, {"id": 1, "name": "Ocean", "color": "#1b4266", "rule": "..."}, ...],
    "relief": [{"id": 0, "name": "Flat", "rule": "..."}, ...],
    "cover":  [{"id": 3, "key": "forest_mixed", "name": "Forest", "color": "#43703f", "worldcover": [10], "rule": "..."}, ...]
  },
  "states":   [{"fips": "11", "abbr": "SEL", "name": "Seoul", "name_ko": "서울특별시"}],   // fips = 2-digit province code
  "counties": [{"geoid": "41110", "name": "수원시"}],   // geoid = 5-digit si-gun-gu code (일반구 folded into their city)
  "rivers":   [{"name": "Mississippi", "rank": 1, "pts": [x0, y0, x1, y1, ...]}]   // clipped to the map; no lake centerlines
}
```

Cover ids (fixed): 0 none · 1 forest_deciduous · 2 forest_evergreen · 3 forest_mixed · 4 scrub (scrub & desert) ·
5 grassland · 6 pasture · 7 cropland · 8 wetland · 9 urban · 10 barren · 11 ice.
Dominant cover per cell = the largest group among its land samples. A cell is **urban** if NLCD 22+23+24 (developed
low/med/high) ≥ 30% of land samples. NLCD 21 (developed open space) counts toward grassland.

## cities.json

A list sorted by population, descending (koreaciv: 85 cities, from KOSIS via `pipeline/build/stats.py`):

```jsonc
{
  "id": "11000",                  // 5-digit string: province code + "000" for Seoul, Busan, Daegu, Incheon, Daejeon,
                                  // Ulsan, Sejong (each a whole province); "29000" for Gwangju (its five gu inside
                                  // Jeonnam-Gwangju); the si-gun-gu code for every si (41110 = Suwon)
  "name": "Seoul", "name_en": "Seoul", "name_ko": "서울특별시",   // name: name_en without "-si", unless a bigger city has it
  "full": "Seoul",                // "Suwon-si, Gyeonggi" for a si
  "states": ["SEL"], "metro": true, "capital": true,   // metro: always true (no micropolitan tier in Korea)
  "x": 259.8, "y": 180.0,         // centre of the city's most built-up footprint cell (map km)
  "cell": 2166,                   // land cell (owner >= 0), unique per city; banners anchor here
  "population": 9299548, "employed": 4996600,           // resident registration (Dec); Regional Employment Survey
  "yields": {"food": 2700, "production": 545175, "gold": 5.53e14, "science": 1040294, "culture": 62628},  // any may be null
  "jobs": {"manufacturing": 199805, "...": null},       // workers by KSIC section (see nation.json industries)
  "median_income": null, "rent_burden": null,            // no Korean source: null
  "home_value": 828500822, "median_rent": 1124244,       // R-ONE medians (sale price; monthly rent), ₩; provinces,
                                                         // whole-province cities, Gwangju and the nation; else null
  "unemployment": 0.0362,
  "gdp": 5.53e14, "gdp_year": 2023,                      // GRDP, current won; null if unavailable
  "gdp_by_industry": {"manufacturing": 1.2e13, "...": 0}, // GRDP by industry (KOSIS DT_1C91, keys = nation.json
                                                         // gdp_industries; net product taxes excluded, so the sum is
                                                         // ~90–95% of gdp); provinces, whole-province cities, Gwangju
                                                         // and the nation; null for other cities
  "growth": -0.0221, "growth_years": [2021, 2025],       // population change, see below
  "counties": ["11110", "11140", "..."],                 // member si-gun-gu units (world.json counties), sorted
  "footprint": [1990, 2077, "..."],                      // land cells of the city, sorted (see below)
  "pop_series": {"2015": 10022181, "...": null, "2025": 9299548},   // December of each year, today's borders
  "ranks": {"population": 1, "gdp": 1, "gdp_per_capita": 15, "growth": 43,
            "food": 61, "production": 1, "gold": 1, "science": 1, "culture": 1},     // 1 = top; null if value null
  "peers": ["26000", "28000", "..."]                     // ids of the 5 cities closest in population
}
```

* **Money is won (KRW)**: the Gold yield has `"unit": "krw"` and the frontend formats it with ₩.
* **`footprint`**: a land cell (`owner >= 0`) belongs to a city when at least 4 of its 7 si-gun-gu samples
  (`_world.county_samples`) are the city's units; a city with no such cell gets the cell with the most samples. The
  city's own `cell` is always included, so `footprint` is never empty.
* **`cell`, `x`, `y`**: the footprint cell with the highest WorldCover "developed" share (many si cover farmland and
  mountains around one urban core); bigger cities choose first, and a city whose cells are all taken moves to a free
  cell up to 2 rings away.
* **Statistics**: provinces and the nation are sums of their matched si-gun-gu rows on 2026 borders (`stats.py` prints
  where that differs from a published total). Incheon's pre-2026 Jung-gu, Dong-gu and Seo-gu count only in Incheon's
  total; a province without si-gun-gu rows (Sejong) takes its province total. Data years: population and employment
  2025, jobs 2024, Food 2024 H1, GRDP 2023 (nation.json `vintage`, `gdp_vintage`).
* **`ranks`**: rank among all cities, 1 = highest, for `population`, `gdp`, `gdp_per_capita` (`gdp / population`),
  `growth` (1 = fastest growing) and each yield key. `null` where the value is null; non-null ranks are a permutation
  of 1..N, ties broken by population.
* **`peers`**: the 5 other cities whose population is closest to this one's, by ratio (|log(p / q)|), nearest first.

**Growth** (cities, states and `nation.nation`): `growth = population(end) / population(2021) - 1`, a fraction, over
`growth_years = [2021, end]`, where `end` equals nation.json `year`. Both populations are December resident
registration counts summed over today's si-gun-gu units, so a border change (Gunwi joining Daegu in 2023) is not
growth. `growth` is **null** (never a guess) when a year is missing or |growth| > 50% (a sanity cap; Korean new towns
do grow fast: Yangju +25%). `check` fails if a state or the nation has none while `growth_years` is set, if rows
disagree on `growth_years`, or if it does not end at nation.json `year`.

## states.json

A list in the same order as world.json `states` (16 provinces), each with the same economic fields as a city plus
`fips`, `abbr`, `name`, `name_ko`, `growth`/`growth_years` (as above), `ranks: {yieldKey: 1..16}` (1 = largest), and
`label: {x, y, angle, size}`, an optional suggested anchor for the big province name (`angle` in degrees clockwise,
`size` a font height in map km, clamped to 14..110 km). The frontend computes its own labels (web/js/world.js).

Also, per state:

```jsonc
"land": {"forest": 0.91, "crop": 0.056, "pasture": 0.0, "grass": 0.015, "shrub": 0.0, "wetland": 0.0,
         "developed": 0.016},   // Gangwon; or null
"energy": null                  // MW of mapped power plants (resources.json); null until resources.json is built
```

* **`land`**: land-cover shares as **0..1 fractions**: the mean of world.json `pct` over the state's cells
  (`owner == index`) that have land-cover samples (`cover > 0`).
* **`energy`**: MW summed from resources.json items of every type with unit `MW` (the mapped sites only, not the
  province's total capacity; `note` says so); `null` if resources.json was not built.

## nation.json

```jsonc
{
  "vintage": "KOSIS: resident registration, December 2015–2025; Regional Employment Survey 2025 H2; ...", "year": 2025,
  "gdp_vintage": "KOSIS: GRDP 2023 (current prices)",
  "nation": { /* same economic shape as a city: sums of the provinces */ },
  "yields": [{"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f",
              "unit": "workers|krw", "industries": ["agriculture"], "description": "..."}],
  "industries": {"agriculture": "Agriculture, forestry & fishing (employed residents)", "manufacturing": "Manufacturing"},
  "gdp_industries": {"agriculture": "Agriculture, forestry & fishing", "government": "Public administration & defence"}
}
```

* **Yields**: Food = employed residents in agriculture, forestry & fishing (where they live; the establishment survey
  misses farm households); Production = manufacturing + construction + mining, Science = professional/scientific +
  information & communication, Culture = arts, sports & recreation (workers of establishments, where they work);
  Gold = GRDP. `jobs` keys are KSIC sections; there is no public administration (section O is not surveyed).

## lenses.json

Produced by `pipeline/build/lenses.py` from the `_units` interim (`pipeline/build/units.py`: KOSIS tables matched to
the 230 si-gun-gu of 2026) and world.json land cover.

```jsonc
{
  "vintage": "KOSIS: resident registration by age, 2026-11; …; census 2025",
  "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
             {"id": "knowledge", "name": "Knowledge"}, {"id": "land", "name": "Land"}],
  "lenses": [{
    "id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
    "unit": "people / km²", "format": "int|krw|pct|float|minutes|years|category",   // pct values are fractions (-1..1)
    "scale": "log|linear", "domain": [1, 2000],   // 2nd–98th percentile of the hex values, unless the lens fixes it
    "ramp": ["#..", "..."], "higher_is": "good|bad|neutral",
    "source": "kosis_age", "description": "...",
    "values": [number|null],       // per cell; null off South Korea
    "note": "..."                  // optional: a short caveat the legend always shows
  }]
}
```

Spreading: a si-gun-gu's population is spread over its hexes by its share of sample points (world.py); a gu that no
sample hits goes in full to the hex holding its centroid (or the nearest land hex). `density` = people ÷ the hex's land
area, so Σ density × land area equals the si-gun-gu total (`check` holds it to ±0.5%). Every other si-gun-gu lens is
the population-weighted mean of the units in the hex.

| id | group | format | measure (period) | source |
|---|---|---|---|---|
| `density` | people | int, log | registered residents ÷ land (2026-11) | `kosis_age` |
| `growth` | people | pct, **domain fixed [-0.15, 0.15]**, diverging | change in residents, Dec 2021 → Dec 2025 | `kosis_population` |
| `age` | people | years | median age, from single-year counts (2026-11) | `kosis_age` |
| `ageing` | people | pct | share aged 65+ (2026-11) | `kosis_age` |
| `extinction` | people | float, **domain fixed [0, 1.5]**, higher_is good | women 20–39 ÷ residents 65+ (2026-11); `note` gives the 0.5 / 0.2 thresholds | `kosis_age` |
| `tfr` | people | float | total fertility rate (2025) | `kosis_births` |
| `foreign_born` | people | pct | foreign residents ÷ all residents (2024) | `kosis_foreign` |
| `income` | prosperity | krw | average taxable pay per wage earner, where they live (2023) | `kosis_wages` |
| `gdp_pc` | prosperity | krw, log | GRDP (2023) ÷ residents (2023) | `kosis_grdp` |
| `unemployment` | prosperity | pct, higher_is bad | unemployed ÷ labour force (2025 H2) | `kosis_labour` |
| `homeownership` | prosperity | pct | households in their own home ÷ households (2025 census) | `kosis_census` |
| `home_price` | prosperity | pct, **domain fixed [-0.3, 0.3]**, diverging | change in the R-ONE sale price index of all housing, Oct 2021 → Oct 2026; null where R-ONE has no index (74 of 82 gun, Incheon's new gu) | `rone` |
| `bachelors` | knowledge | pct, higher_is good | Korean nationals 25+ with a 4-year degree or higher ÷ all 25+ (2025 census) | `kosis_census` |
| `forest`, `farmland`, `developed` | land | pct | world.json `pct` (forest; crop + pasture; developed) ÷ 100 | `worldcover` |

Only the age table is on 2026 borders. In the others, Incheon's four new gu (제물포구, 영종구, 서해구, 검단구) have no
row and stay **null** (never estimated); those lenses carry a `note` saying so. `lenses.py` `check(web_dir)` verifies
the fixed domains and prints each lens's range.

**Categorical lenses** (`"format": "category"`, none built yet): each value is an integer index into `categories`
(or null); `"categories": [{"id", "name", "color", "description"?}]` (≥ 2), `ramp` = their colours in order,
`"scale": "linear"`, `"domain": [0, n - 1]`. `check` enforces this.

## resources.json

Power plants, built by `pipeline/build/resources.py` from `kosis_power` (KEPCO per-plant capacity, end of 2025) and
`wikidata_places` (locations, matched by name).

```jsonc
{
  "version": 1, "vintage": {"capacity": "...", "locations": "Wikidata"}, "sources": ["kosis_power", "wikidata_places"],
  "types": [{"id": "nuclear", "name": "Nuclear plant", "category": "energy", "emoji": "☢️", "icon": "r-nuclear",
             "color": "#e8d44d", "unit": "MW", "description": "...", "source": "kosis_power"}],
  "items": [{"type": "nuclear", "name": "Kori Nuclear Power Plant", "name_ko": "고리", "value": 7350,
             "detail": "KEPCO: 고리", "qid": "Q...", "x": 456.9, "y": 449.9, "cell": 5392, "cbsa": "26000", "state": "BSN"}],
  "unplaced": ["고성 (coal_plant, 2080 MW)"],     // plants over the threshold Wikidata does not locate: left off
  "summary": {"note": "...", "national": {"nuclear": {"count": 5, "value": 26050, "unit": "MW"}},
              "states": {"BSN": {"nuclear": {"count": 1, "value": 7350, "unit": "MW"}}}}   // only types present
}
```

* Types (rank order): nuclear, pumped_storage, hydro, coal_plant, gas_plant; every unit is MW. Thresholds are in each
  type's `description`. Solar and wind are not in KEPCO's per-plant tables, so they are absent; there are no mines.
* `state` = province abbreviation of the item's cell; `cbsa` = the cities.json city holding the cell's si-gun-gu, or null.
* A plant is never placed at a guessed point: no Wikidata match → `unplaced`.

## counties.json

One row per si-gun-gu on the map (world.json `counties` order), **column-oriented**, built by
`pipeline/build/counties.py` from the same `_units` interim as the lenses:

```jsonc
{
  "vintage": "KOSIS: resident registration by age, 2026-11; census 2025",
  "fields": [{"key": "population", "label": "Population", "format": "int", "unit": "people", "higher_is": "neutral",
              "source": "kosis_age", "description": "..."}],    // one entry per column, in column order
  "columns": ["geoid", "name", "name_ko", "state", "population", "land_km2", "density",
              "growth", "age", "ageing", "pop_65", "extinction", "tfr", "foreign_born", "foreign", "income", "gdp_pc",
              "unemployment", "homeownership", "owners", "bachelors", "graduates",
              "forest", "crop", "developed", "cbsa", "cell"],
  "rows": [["11110", "Jongno-gu", "종로구", "SEL", 135461, 23.9, 5668.6, -0.0528, 48.1, ...]]
}
```

* `geoid` = 5-digit 2026 code; `name` = KOSIS English name, `name_ko` = Korean; `state` = province abbreviation.
* Lens columns have the lens id and its exact value for the unit. `pop_65`, `foreign`, `owners` and `graduates` are
  the counts behind `ageing`, `foreign_born`, `homeownership` and `bachelors`, so provinces and cities can be summed
  exactly (count ÷ share = the base).
* `land_km2` = area of the unit's dong outlines on the equal-area projection; `density` = population ÷ `land_km2`.
* Land shares (`forest`, `crop`, `developed`) = mean hex share over the unit's sample points; null for small gu that
  no sample hits.
* `cbsa` = the cities.json city the unit belongs to (its province's city for Seoul, Busan, Daegu, Incheon, Daejeon,
  Ulsan, Sejong; `29000` for Gwangju's gu; the unit itself for a si), or `null` for a gun.
* `cell` = the land hex nearest the unit's centroid (in its own province where possible).
* `format` is a lens format, `text` or `km2`; `pct` values are fractions (-1..1). `null` always means no data.

## Optional map-layer files

Every file below is **optional**: the app and `check` work without it, and each owning builder validates its own file with
a `check(web_dir)` (see Pipeline conventions). Shared rules:

* Top level always has `"version": 1`, `"vintage"` (a human string, or `{part: string}`), and `"sources": [source ids]`
  (sources.json ids, so the Almanac can cite them).
* `cell` = a world.json cell index (pointy-top odd-r, `row * cols + col`); a site's `cell` is a US land cell (`owner >= 0`)
  unless stated. `x`, `y` = map km. `county` = 5-digit GEOID from world.json `counties` (or null), `cbsa` = a cities.json
  `id` (or null), `state` = postal abbr.
* Money is **US dollars** (not thousands or millions) unless the key says otherwise (`_musd`); shares are 0..1 fractions;
  `null` = unknown, never `0`. A value that is a **lower bound** (suppressed parts left out) says so (`lower_bound: true`
  or a `suppressed` count).
* Rules that pick things (districts, wonders, routes) are published inside the file as text (`rule` / `rules`) so the UI
  and the Almanac can quote them.
* **Loading** (browser): `infrastructure`, `military`, `wonders`, `trade` load eagerly right after the first frame (keep
  each **under ~300 kB**); `citizens`, `districts`, `disasters` load on demand with `app.loadData(name)`.

### citizens.json (lazy)

Per city, the citizen mix for the City View's person icons, from KOSIS (`kosis_citizens`, ages from `_units` /
`kosis_age`), built by `pipeline/build/citizens.py`. Figures are computed in the pipeline with **largest-remainder
rounding** (each row's figures sum exactly to its `figures` count), so the frontend only draws icons. About 150 kB.

```jsonc
{
  "version": 1, "vintage": "…", "year": 2025, "sources": ["kosis_citizens", "kosis_age"],
  "figures": {"workforce": 20, "age": 10, "commute": 10},   // icons per row (education/households: rounded in the UI)
  "rows": {"workforce": "Employed residents 15+ by occupation", "age": "…", "commute": "…", "education": "…", "households": "…"},
  "groups": {   // the categories of each row, in display order; every entry has "label", "lines" and an "icon" id
    "workforce": [{"key": "executive", "label": "Managers & professionals", "icon": "c-executive", "lines": "DT_1ES3A31S 05"},
                  {"key": "clerk"}, {"key": "service"}, {"key": "farmer"}, {"key": "maker"}, {"key": "builder"}],
    "age": [{"key": "child"}, {"key": "young"}, {"key": "midlife"}, {"key": "elder"}],
    "commute": [{"key": "car"}, {"key": "bus"}, {"key": "rail"}, {"key": "multi"}, {"key": "walk"}, {"key": "other"}],
    "education": [{"key": "less_than_hs"}, {"key": "high_school"}, {"key": "some_college"}, {"key": "bachelors"}, {"key": "graduate"}],
    "households": [{"key": "one_person"}, {"key": "couple"}, {"key": "family"}, {"key": "single_parent"}, {"key": "multigen"}, {"key": "other_household"}]
  },
  "rule": {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2, "text": "…"},
  "national": { /* a row for South Korea (sum of the provinces); "specialists": [] */ },
  "cities": {"11000": { /* a row */ }}   // every cities.json id; null only when every row is null
}
// a row:
{
  "workforce": {"total": 4996600, "counts": {…}, "shares": {…}, "figures": {…}} | null,   // survey, thousands × 1000
  "age": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}, "median": 45.9} | null,
  "commute": {"total": …, "counts": {…}, "shares": {…}, "figures": {…}, "withheld": 2} | null,   // commuters 12+
  "education": {"total": …, "counts": {…}, "shares": {…}, "bachelors_plus": 0.48} | null,      // Korean adults 25+
  "households": {"total": …, "counts": {…}, "shares": {…}, "one_person": 0.41} | null,
  "specialists": [{"row": "commute", "key": "rail", "share": 0.313, "national": 0.106, "ratio": 2.95}]
}
```

* A city adds up its si-gun-gu; the cities that are a whole province (Seoul, the metropolitan cities, Sejong) take the
  province's sum of every table row, so Incheon's pre-2026 gu still count. A row is null when a member unit has no
  value — never zeros. Sejong's occupations come from the survey's province table (DT_1ES3B06J).
* Census cells: `-` is 0; `X` (withheld, a small count) counts as 0 and the row's `withheld` says how many; with
  withheld cells `total` is the sum of the categories (not the published total), so shares add up.
* `specialists`: as before (≥ 1.5× up to 4, ≤ 0.67× up to 2; under 1% both here and nationally skipped).

Category → KOSIS items. Workforce (DT_1ES3A31S, KSCO major groups as the survey publishes them): executive 05 (managers
& professionals), clerk 30, service 35 (service & sales), farmer 60, maker 65 (craft, machine operators, assemblers),
builder 90 (elementary). Age (`_units` age_dist): child 0–17, young 18–34, midlife 35–64, elder 65+. Commute
(DT_1PA2503): car T103 + T104, bus T105 + T106 + T107, rail T108 + T109, multi T300, walk T101, other T102 + T110 +
T111 + T120. Education (DT_1PM2501, 6+ minus the under-25 groups): less_than_hs T90 + T20 + T30, high_school T40,
some_college T50 + T60 − T61, bachelors T61, graduate T70 + T80. Households (DT_1JC1515): one_person T6010, couple T2021,
family T3021, single_parent T3031 + T3041, multigen T4011 + T5010, other_household T1010 − the others.

### districts.json (lazy)

Real industry specialisation from the Census on Establishments via SGIS (`sgis`, 35 KSIC codes, workers where the
establishment is), as strategy-game districts, built by `pipeline/build/districts.py`. LQ = (city workers in the
district's KSIC codes ÷ city workers in all industries) ÷ (the same national ratio). SGIS withholds some si-gun-gu
values ("N/A"): those are left out and counted (`suppressed`), and the value is a lower bound. Power generation (D35,
D351) counts workers minus establishments, to leave out one-person solar plants.

```jsonc
{
  "version": 1, "vintage": "Census on Establishments 2024 (SGIS)", "year": 2024, "sources": ["sgis"],
  "rule": {"min_lq": 1.25, "min_jobs": 1000, …, "text": "…(quote this in the UI)…"},
  "catalog": [{"id": "campus", "name": "Campus", "icon": "d-campus", "color": "#4a7bd0",
               "ksic": ["M70", "P853", "J62", "J582", "J63"], "sub": {"M70": "Research labs", …},
               "badge": {"id": "scientific", "label": "Knowledge city", "labels": {…}}, "description": "…", "caveat": null}],
  "industries": {"C261": {"title": "Semiconductors", "us_emp": 160000}},   // us_emp = the national workers (kept name)
  "national": {"emp": 25126486},
  "cities": {"11000": {
    "emp": 5674626, "rows": 25,                                   // SGIS rows summed
    "top": [{"ksic": "J582", "emp": 60000, "lq": 2.6, "suppressed": 0, "lower_bound": false}],
    "districts": [{"id": "campus", "lq": 1.9, "emp": 511000, "share": 0.09, "sub": "J582", "sub_lq": 2.6,
                   "sub_emp": 211000, "sub_lower_bound": false, "via": "broad", "strength": 241000,
                   "suppressed": 3, "lower_bound": true}],
    "badge": {"id": "scientific", "label": "Knowledge city", "district": "campus", "basis": "sgis", "text": "…"} | null
  } | null},
  "counties": {"41110": {"emp": …, "districts": [["industrial_zone", 2.1, 90000]]}}
}
```

Districts (fixed ids, in this order; KSIC 11th): campus (M70, P853, J62, J582, J63), commercial_hub (K; K6612, K65),
industrial_zone (C, B; C30 cars, C261 chips, C21 pharma, C19 refining, C24 metals, C311 ships), harbor (H50, H5292),
theater_square (R90, J59, J60), entertainment_complex (R91, I55; R9124 casinos), aerodrome (H51, H5293, C313),
government_plaza (O841, O842, O844, O845: public administration without defence O843), aqueduct (D35, E36; D351 power).
No encampment (no military layer) and no IPEDS "College town" rule.

* **Rule**, ranking, Harbor's water test and the **badge** as in the original design (LQ ≥ 1.25 and ≥ 1,000 jobs or ≥ 1%
  of the city's; or a speciality with LQ ≥ 3; ranked by `strength`, up to 5; an extreme district with LQ ≥ 6 and ≥ 3%
  names the badge). A Government plaza in the capital is "Capital city".
* Rows: SGIS answers on Statistics Korea codes; a city's 일반구 rows fold into it. Whole-province cities sum every row of
  their province (Gwangju: statistics province 24), so Incheon's pre-2026 gu still count.

### gutiles.json (lazy)

The City View's gu tile map, built by `pipeline/build/gutiles.py` from `_units` centroids: one pointy-top hex per member
si-gun-gu of every city with two or more (the 7 metropolitan cities, gun included). Units keep their arrangement (north
up); outlying gun are pulled in to just past the core. Figures come from counties.json.

```jsonc
{"version": 1, "orientation": "pointy",
 "cities": {"11000": [{"geoid": "11110", "q": 3, "r": 2}]}}   // axial (q, r), min q and r are 0; no two units share one
```
* Suppressed county rows (`disclosure_code` N, published as 0) are left out of the sums: `suppressed` = how many member
  counties had a withheld part of that value, `lower_bound` = suppressed > 0 (the UI shows "≥"). A value with no
  disclosed county at all is null, never 0. Big single employers are often withheld (e.g. the University of Michigan in
  Ann Arbor, Penn State), so Campus undercounts some college towns.
* Encampment here is QCEW NAICS 928110 (civilian DoD staff and state Guard employees). Uniformed troops come from
  military.json `cities`: the City View shows an Encampment when either file has one, with military.json's tier label.
* QCEW leaves out the self-employed, most farm workers, railroads and uniformed military; jobs are counted where the
  employer's establishment is, not where workers live.

### infrastructure.json (eager)

Tile improvements: roads and rail rasterised onto hex links (no polylines), plus ports and airports as sites. Built by
`pipeline/build/infrastructure.py` from `natural_earth_roads` (NE 1:10m, pinned v5.1.2), `kosis_transport` (2025
airport and port statistics) and `wikidata_places` (site locations).

```jsonc
{
  "version": 1, "vintage": {...}, "sources": ["natural_earth_roads", "kosis_transport", "wikidata_places"],
  "rules": {"roads": "...", "rail": "...", "ports": "...", "airports": "..."},
  "road_classes": [{"id": "expressway", ...}, {"id": "major", ...}], "rail_tiers": [...],
  "hubs": {"L": "Large airport (10M+ passengers)", "M": "...", "S": "Small airport"},
  "roads": [[a, b, cls, name|null]],   // a < b, neighbouring land cells; cls 0 expressway, 1 major
  "rail":  [[a, b, tier]],
  "ports": [{"id": "Q12438381", "name": "Port of Busan", "name_ko": "부산", "rank": 1, "gt": 1358438914, "calls": 86440,
             "year": 2025, "x": .., "y": .., "cell": .., "county": "26380", "cbsa": "26000", "state": "BSN"}],
  "airports": [{"id": "ICN", "name": "...", "name_ko": "인천", "hub": "L", "passengers": 74071475, "flights": 425760,
                "cargo_t": 4032061, "year": 2025, "x": .., "y": .., "cell": .., "county": .., "cbsa": .., "state": ..}],
  "unplaced": {"ports": ["서귀포"], "airports": []}
}
```

* Ports: trade ports whose ships add up to at least 30M gross tons in the year (`gt` = ships' gross tonnage, a measure
  of traffic, not cargo; `calls` = ship arrivals and departures). Airports: every airport with scheduled traffic.
* There is no trade.json (freight origin–destination data needs a KTDB application) and no military.json (no military
  layer in koreaciv).

### wonders.json (eager)

Built by `pipeline/build/wonders.py` from `kosis_parks` (national park visitors) and `wikidata_places`.

```jsonc
{
  "version": 1, "vintage": {...}, "sources": ["kosis_parks", "wikidata_places"],
  "rules": [{"id": "national_park", "kind": "natural", "kinds": ["natural"], "text": "..."},
            {"id": "world_heritage", "kind": "landmark", "kinds": ["landmark", "natural"], "text": "..."}],
  "national": {"park_visits": 43300000, "park_visits_year": 2025, "world_heritage_sites": 19},
  "wonders": [{"id": "np-bukhansan", "name": "Bukhansan National Park", "short": "Bukhansan", "name_ko": "북한산",
               "kind": "natural", "rule": "national_park", "rank": 1,
               "metrics": {"visits": 7533114, "year": 2025, "unit_type": "National Park"},   // world_heritage: {inscribed, whs}
               "cells": null, "curated": false, "qid": "Q...", "x": .., "y": .., "cell": .., "county": .., "cbsa": .., "state": ..}],
  "unplaced": {"national_park": ["팔공산"], "world_heritage": []}
}
```

* `rank` is unique within a rule: national parks by visitors, World Heritage sites by inscription year.
* World Heritage lists whole properties only (UNESCO id without a part suffix), each at its single Wikidata point.

### disasters.json (lazy)

Province-level natural disaster damage, built by `pipeline/build/disasters.py` from `kosis_disasters`. No county-level
data, no disaster lens, no counties.json column.

```jsonc
{
  "version": 1, "vintage": "...", "sources": ["kosis_disasters"], "years": [2020, 2024],
  "unit": "won (current prices)", "rule": "...",
  "states": {"GBK": {"by_year": {"2020": 1.2e11, "...": 0}, "total": 7.44e11}},   // Gwangju added into JNG
  "national": {"by_year": {"2020": 1318177372000, "...": 0}, "total": 3845821241000}
}
```

A province-year KOSIS leaves blank is null (and makes `total` null); "-" (no damage) is 0.

## sources.json

A list of `{id, title, publisher, homepage, license, description, used_for, vintage, files: [{file, url, retrieved, sha256, bytes}]}`.
`files` lists only files the latest `process()` used (`_files`), or every manifest entry if the source didn't say. A file
saved by `download_prefix()` has a `partial` note in the manifest, and its `sha256`/`bytes` describe the saved part.

## Translation (web/i18n)

Data files stay in English. The Korean site translates their display text when it loads them: `web/i18n/fields.json`
lists, per file, the paths of the text fields to translate (`a.b`, `list[].x`, `map.*`; a trailing `~` also matches
`{placeholder}` patterns in the table; a leading `!` marks a field the tests check but the code translates where it
shows it, because code compares the English value). Each text must be a key of `web/i18n/ko.json`. Renaming a field
or adding display text to a data file means updating `fields.json` and `ko.json`; `tests/test_i18n.py` fails until
both agree. Place names are not in the table: objects with `name` and `name_ko` swap them on the Korean site.

## Browser module boundaries (web/js)

* `world.js`: `prepareWorld(world, cities, extras) → w` with `w.grid`, `w.raw`, `w.stateColor[]`, `w.cityByCell: Map<cell, city>`;
  `applyLens(w, lens, band = null)` sets `w.colors`/`w.rgb`; exports `WATER = -1`, `FOREIGN = -2`.
* `camera.js`: `Camera` with `fit()`, `toScreen()`, `toWorld()`, `zoomAt()`, `panBy()`, `centerOn()`, `flyTo(x, y, scale, ms)`,
  `step(dt) → bool stillMoving`, `view()`.
* `render/*`: map drawing and banners. `main.js` owns input, state and wiring. `ui/*` owns DOM panels.
* The `state` object (owned by `main.js`, read by `render/*`): `cities`, `lens` (a lenses.json lens or null = terrain),
  `band` (`[t0, t1]` in normalised lens units 0..1, or null: cells outside are dimmed, see `applyLens`), `hoverCell`,
  `selectedCity` (a city object or null), `selectedState` (a state index, abbr, fips or `{index|abbr|fips}`, or null;
  resolved with `world.js` `stateIndex(w, ref)`), `showResources`.
* `render/snapshot.js`: `renderToCanvas(target, cam, w, state, nation, opts) → {cam, hits}` draws a full frame off-screen
  (share images, OG cards) without touching the on-screen cache. `target` is a canvas, OffscreenCanvas or 2D context;
  `opts`: `banners = true`, `overlay = true`, `dpr = 1`, `fit = "contain"|"cover"|"same"`, or an explicit `scale`, `x`, `y`.

## Browser extension API (window.__app; main.js "extension API", app/api.js)

Extensions live in `web/js/ext/<name>/index.js` and export `install(app)`; `ext/index.js` loads `cityView`, `advisors` and
`layers` (roads, rail, forts, ports, airports, wonders and trade routes). The API:

**Data.**
* `app.data.<name>`: the core files (`world`, `cities`, `states`, `nation`, `lenses`, `resources`, `sources`) are loaded
  before anything runs. Optional files: `undefined` until loaded, `null` when missing (404) or invalid.
* `app.loadData(name) → Promise<data | null>`: loads `data/<name>.json` once (cached promise; later calls return the same
  promise) and sets `app.data[name]`. Emits `"data"` `{name, data}` when it arrives. `infrastructure`, `military`,
  `wonders`, `trade` are requested automatically right after the first frame; `citizens`, `districts`, `disasters` (and
  `counties`) only when something calls `loadData`. `app.loadCounties()` = `app.loadData("counties")`.

**Static map layers** (art that belongs in the cached map, drawn once per cache render):

```js
const off = app.registerStaticLayer({
  id: "roads",                 // unique; registering the same id again replaces the layer
  z: 55,                       // where it draws among the built-in steps (app.layerZ / render/map.js Z)
  draw(ctx, vp, w, o) {},      // required. ctx starts in world km (saved/restored around the call)
  visible() { return on; },    // optional; false = not drawn, not hit-tested (part of the cache key)
  sig() { return "v1"; },      // optional; any string that changes when the art must re-render (cache key)
  minRpx: 6, maxRpx: Infinity, // optional zoom range in hex radius css px (drawn when minRpx <= Rpx < maxRpx)
  hit(xKm, yKm, Rpx) { return item | null; },   // optional hover / click test, pointer in world km
  tooltip(item) { return "<b>html</b>" | {text: "plain"} | null; },  // optional; a string is HTML: escape data yourself
  click(item, ev) { return true; },             // optional; true consumes the click (see below)
  warm(ctx, vp, w, o) {},      // optional; paint sprites for vp's zoom in idle time (stamps may land anywhere)
  snapshot: true,              // default true: drawn into share images too
});
off();   // or app.unregisterStaticLayer("roads" | layer)
```

* `o` = `{Rpx, s, dpr, lod, lens, selectedCity, showResources, snapshot, app, cells, range: {r0, r1, c0, c1},
  world(), screen(), toScreen(x, y) → [css px]}`. `cells` are the visible cell indices; `o.screen()` switches ctx to
  screen css px of the cache canvas (use `o.toScreen`), `o.world()` back. Use sprites (`render/art/sprites.js`
  getSprite/drawSprite) for anything richer than a few paths.
* Built-in z steps: `WATER 10`, `LAND 20` (land tiles), `GRID 30`, `GLYPHS 40` (terrain), `RIVERS_BORDERS 50`, `CITIES 60`
  (city tiles), `FOG 70` (edge mist), `RESOURCES 80` (screen-space icons), `LABELS 90` (state names). A layer with z
  between two steps draws after the lower one; equal to a step = right after it. Suggested slots: 45 terrain
  improvements, **55 roads and rail**, 58 restricted ground / protected land hatching, **65 sites** (ports, airports,
  forts, wonders, plaques), **85 trade routes** (above resources, under state names).
* The cache key includes every layer's id, `visible()` and `sig()`, so toggling or restyling re-renders the cache and
  nothing else does. Errors in `draw`/`hit`/`sig`/... are logged once per layer and the layer is skipped.
* **Performance**: nothing may animate continuously (an idle map draws no frames); keep each layer under ~3 ms per cache
  render at typical zooms (time it with `drawStatic(..., {layers: app.staticLayers(), timings: T})`: it reports
  `layer:<id>`); precompute geometry once (not per draw); cull to `vp`.
* `app.staticLayers()` lists the registered layers; `app.hitLayer(mx, my)` (screen css px) → `{layer: id, item} | null`.

**Hover and click.** The hover tooltip asks the layers (highest z first, only those drawn at the current zoom) after the
city banners: the first non-null `hit()` wins and its `tooltip(item)` is shown (the cell tooltip otherwise). The
`"hover"` event payload is `{cell, city, resource, x, y, layer, item}` (`layer` = id or null). A click builds
`ev = {cell, city, resource, state, x, y, pointerType, layer, item}`; outside a mode the layer's `click(item, ev)` goes
first (true consumes it), then the `"mapclick"` handlers, then the default (select city/state). While a mode is active
(City View, advisors) the `"mapclick"` handlers go first and the layer's `click` only after them.

**Map toggles.** `app.ui.addMapToggle({id, label, icon, get() → bool, set(on), title?, default?}) → remove()`: a switch
in the "Map" menu next to the Resources toggle in the lens dock (one button + a small menu, so it fits phones). `set` is
yours (flip the state your layer's `visible()` reads); main redraws. The hash key `layers` lists the switches that are on
(`#layers=roads,rail,military`, `layers=none`) and is written only while some switch differs from its default; switches
added after load are set from it, and ids whose extension has not loaded yet stay in the URL. `app.ui.mapToggles()` →
`[{id, label, on}]`. `app.ui.setMapToggle(id, on) → bool` switches one from code exactly as the menu would (redraw,
hash), e.g. an advisor's "show roads, rail and forts" button; false if no toggle has that id (yet).

**URL.** Core keys: `lens`, `city` (CBSA id), `state`, `at`, plus extension keys (`advisor`, `layers`, ...).
* `#state=` accepts a FIPS code (`48`, `6`), a postal code (`TX`, `tx`) or a state name; a link keeps the form it
  was opened with.
* `at=x,y,z`: `x`, `y` = the map-km point at the centre of the screen (rounded), and `z` = **log2(camera scale ÷
  home-fit scale)**, the zoom relative to the "whole country fits" view: `0` = home framing, `1` = twice as close,
  negative = zoomed out past it. It is relative so a link frames the same area on any screen size; it is *not* the
  absolute scale (css px per km) that `app.flyTo(x, y, scale)` and `camera.scale` use. Convert with
  `scale = fitScale × 2^z`. `at` is written only once the user (or an extension) has moved the camera.
* When the hash is written: during a fly-to the link names the **destination** right away (within one 350 ms debounce
  of the flight starting); after a pan or wheel zoom it catches up 350 ms after the camera settles; `app.setMode`
  writes it on the next task. Lens, selection and mode changes push a history entry (Back undoes them); camera moves
  replace the current one. `app.hash.flush()` writes immediately (Share calls it before copying).

**Optional state and debug handles** (not data contracts; don't rely on them from other extensions without asking):
* `state.cityBadges`: an optional `Map<city id, {label, color: "#rrggbb"}>` that `render/banners.js` reads to draw a
  city-type tab on banners that show their yield row. Filled by `ext/cityView` from districts.json; absent = no tabs.
* `app.cityView.model`: read-only getter on the City View's current model (debugging).
* `app.mapArt = {model, on, layers}`: added by `ext/layers` for debugging. `model` holds `installations`, `ports`,
  `airports`, `wonders`, each item `{data (the json row), cell, x, y}`. The layers' hit items have the shape
  `{kind: "fort"|"range"|"port"|"airport"|"wonder"|"route", data}` (route items: `data.route` with `a`/`b`); the
  advisors rely on that shape for map-to-dashboard links, so keep it.

**Who reads which fields.** The advisors read every counties.json column after `cell`, districts.json `cities` and
`counties`, citizens.json `cities`, resources.json, infrastructure.json, wonders.json and disasters.json; the City View
reads citizens.json, districts.json, gutiles.json and infrastructure.json `cbsa`. Update `web/js/ext/advisors` and `web/js/ext/cityView`
when renaming a field in those files.

**Lenses.** Legend ticks print numbers only (plus short units: %, $, min, /km²); a longer `unit` is printed once under
the ticks, so keep `unit` a plain phrase ("adherents per 100 residents"), not part of the number. `lens.note` is shown in the legend; `format: "category"` lenses get a swatch legend (see lenses.json).

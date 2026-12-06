"""Builder helpers for the City view, Explorer and Advisors: footprints, ranks, peers,
resource summaries and state land shares / energy (pure functions on tiny inputs)."""

import unittest

from pipeline.build import cities, counties, resources, states


class FootprintTest(unittest.TestCase):
    world = {
        "owner": [0, 0, 0, -1],
        "counties": ["41110", "41130", "41150"],
        # cell 0: 6 of 7 samples in 41110/41130; cell 1: 3 + 3 + 1 none; cell 2: all 41150; cell 3: water
        "county_samples": [[0, 0, 1, 1, -1, 0, 0], [0, 0, 0, 2, 2, 2, -1], [2] * 7, [0] * 7],
    }

    def test_majority_of_samples(self):
        self.assertEqual(cities.footprint(self.world, {"41110", "41130"}), {0})
        self.assertEqual(cities.footprint(self.world, {"41150"}), {2})

    def test_small_city_gets_its_best_cell(self):
        world = {**self.world, "county_samples": [[0, 0, 0, 1, 1, 1, 1], [0, 0, 1, 1, 1, 1, 1], [1] * 7, []]}
        self.assertEqual(cities.footprint(world, {"41110"}), {0}, "no majority anywhere: the cell with most samples")

    def test_water_cell_never_in_footprint(self):
        world = {"owner": [-1], "counties": ["41110"], "county_samples": [[0] * 7]}
        self.assertEqual(cities.footprint(world, {"41110"}), set())


class RanksTest(unittest.TestCase):
    KEYS = ["food", "production", "gold", "science", "culture"]

    def city(self, id, pop, gdp, growth, food):
        return {"id": id, "population": pop, "gdp": gdp, "growth": growth,
                "yields": {"food": food, "production": 1, "gold": gdp, "science": None, "culture": 1}}

    def test_ranks_and_peers(self):
        cs = [self.city("A", 1000, 100.0, 0.01, 5), self.city("B", 500, 100.0, None, 9),
              self.city("C", 450, None, 0.05, 1), self.city("D", 100, 1.0, 0.02, 1)]
        cities.add_ranks(cs, self.KEYS)
        r = {c["id"]: c["ranks"] for c in cs}
        self.assertEqual([r[i]["population"] for i in "ABCD"], [1, 2, 3, 4])
        self.assertEqual([r[i]["gdp_per_capita"] for i in "ABCD"], [2, 1, None, 3])
        self.assertEqual([r[i]["growth"] for i in "ABCD"], [3, None, 1, 2])
        self.assertEqual([r[i]["food"] for i in "ABCD"], [2, 1, 3, 4])  # tie C/D keeps population order
        self.assertIsNone(r["A"]["science"])
        self.assertEqual(set(r["A"]), {"population", "gdp", "gdp_per_capita", "growth", *self.KEYS})
        self.assertEqual(cs[1]["peers"][:2], ["C", "A"])  # by ratio: 450/500 is closer than 1000/500
        self.assertTrue(all(c["id"] not in c["peers"] and len(c["peers"]) == 3 for c in cs))


class ResourceSummaryTest(unittest.TestCase):
    def test_summary(self):
        types = [{"id": "nuclear", "unit": "MW"}, {"id": "hydro", "unit": "MW"}, {"id": "gas_plant", "unit": "MW"}]
        items = [{"type": "nuclear", "value": 500, "state": "BSN"}, {"type": "nuclear", "value": 700, "state": "BSN"},
                 {"type": "nuclear", "value": 600, "state": "GBK"}, {"type": "hydro", "value": 400, "state": "CBK"},
                 {"type": "hydro", "value": 100, "state": None}]
        s = resources.summarize(items, types)
        self.assertEqual(s["national"]["nuclear"], {"count": 3, "value": 1800, "unit": "MW"})
        self.assertEqual(s["national"]["hydro"], {"count": 2, "value": 500, "unit": "MW"})
        self.assertEqual(s["national"]["gas_plant"], {"count": 0, "value": 0, "unit": "MW"})
        self.assertEqual(list(s["states"]), ["BSN", "CBK", "GBK"])
        self.assertEqual(s["states"]["BSN"]["nuclear"]["value"], 1200)
        self.assertNotIn("gas_plant", s["states"]["BSN"])
        self.assertTrue(s["note"])


class StateLandTest(unittest.TestCase):
    def test_land_shares(self):
        keys = states.PCT_KEYS
        world = {"owner": [0, 0, 0, 1], "cover": [1, 7, 0, 1],
                 "pct": {k: ([100, 50, 0, 10] if k == "forest" else [0, 50, 0, 0] if k == "crop" else [0] * 4) for k in keys}}
        land = states.land_shares(world, 0)  # cell 2 has no land-cover samples: left out
        self.assertEqual(land["forest"], 0.75)
        self.assertEqual(land["crop"], 0.25)
        self.assertIsNone(states.land_shares(world, 5))


class CountyFieldsTest(unittest.TestCase):
    def test_fields_cover_requested_metrics(self):
        keys = [f["key"] for f in counties.fields()]
        for k in ("geoid", "name", "name_ko", "state", "population", "land_km2", "density", "growth", "age", "ageing",
                  "pop_65", "extinction", "tfr", "foreign_born", "foreign", "income", "gdp_pc", "unemployment",
                  "homeownership", "owners", "bachelors", "graduates", "forest", "crop", "developed", "cbsa", "cell"):
            self.assertIn(k, keys)
        self.assertEqual(len(keys), len(set(keys)))
        # Only the land shares and the map-hex column are about hexes; lens descriptions drop the percentile note.
        self.assertTrue(all("hex" not in f["description"].lower() or f["key"] in counties.LAND or f["key"] == "cell" for f in counties.fields()))

    def test_every_share_keeps_its_count(self):
        keys = [f["key"] for f in counties.fields()]
        for share, (count, *_) in counties.COUNTS.items():
            self.assertEqual(keys.index(count), keys.index(share) + 1, f"{count} follows {share}")


if __name__ == "__main__":
    unittest.main()

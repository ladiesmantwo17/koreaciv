"""districts builder: SGIS sums with withheld rows, location quotients, the district rule, badges and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import districts as D


def sgis():
    """Nation of 1,000,000 workers; city A = rows 11010 + 11020, B = 21010 (inland)."""
    nat_frac = {"C": 0.08, "B": 0.002, "C30": 0.006, "C261": 0.003, "H50": 0.0005, "H5292": 0.0007, "D35": 0.004,
                "D351": 0.003}
    codes = {c for d in D.CATALOG for c in d["ksic"] + list(d["sub"])}
    workers = {c: {} for c in codes}
    est = {c: {} for c in codes}
    # A: 100,000 workers; manufacturing 20,000+ (one row withheld), cars 6,000 (LQ 10)
    workers["C"].update({"11010": 15000, "11020": None})
    workers["C30"]["11010"] = 6000
    workers["H50"]["11010"] = 3000
    workers["H5292"]["11010"] = 2000
    # B: 50,000 workers; plain-sized manufacturing (LQ 1.0) but semiconductors at LQ 8; 3,000 solar owners
    workers["C"]["21010"] = 4000
    workers["C261"]["21010"] = 1200
    workers["H50"]["21010"] = 3000
    workers["D35"]["21010"] = workers["D351"]["21010"] = 3100
    est["D35"]["21010"] = est["D351"]["21010"] = 3000
    workers["all"] = {"11010": 80000, "11020": 20000, "21010": 50000}
    est["all"] = {}
    prov = {c: {"11": int(1_000_000 * nat_frac.get(c, 0.01))} for c in codes}
    prov["all"] = {"11": 1_000_000}
    prov_est = {c: {"11": 1000} for c in codes}
    prov_est["all"] = {"11": 100000}
    return {"workers": workers, "establishments": est, "province_totals": prov, "province_establishments": prov_est}


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.m = D.Metrics(sgis())

    def test_withheld_rows_are_left_out_and_counted(self):
        v = self.m.industry(["C"], ["11010", "11020"])
        self.assertEqual(v["emp"], 15000)
        self.assertEqual(v["suppressed"], 1)

    def test_all_withheld_is_null_and_absent_is_zero(self):
        self.assertIsNone(self.m.industry(["C"], ["11020"])["emp"])
        self.assertEqual(self.m.industry(["C21"], ["11010"])["emp"], 0)

    def test_totals(self):
        self.assertEqual(self.m.total(["11010", "11020"]), 100000)
        self.assertIsNone(self.m.total(["99999"]))

    def test_power_leaves_out_one_person_plants(self):
        self.assertEqual(self.m.industry(["D351"], ["21010"])["emp"], 100)  # 3,100 workers in 3,000 plants
        self.assertEqual(self.m.nat["D351"], 3000 - 1000)
        self.assertEqual(self.m.industry(["H50"], ["21010"])["emp"], 3000)  # other industries are not netted

    def test_lq(self):
        self.assertAlmostEqual(D.lq(20000, 100000, 80000, 1_000_000), 2.5)
        self.assertIsNone(D.lq(None, 100000, 80000, 1_000_000))
        self.assertIsNone(D.lq(5, 0, 80000, 1_000_000))
        self.assertEqual(D.excess(1000, 0.8), 0)
        self.assertAlmostEqual(D.excess(1000, 4), 750)


class RowsTest(unittest.TestCase):
    class FakeUnits:
        def match(self, prov, name):
            return {("41", "수원시"): "41110", ("11", "종로구"): "11110"}.get((prov, name))

    def test_general_districts_fold_into_their_city(self):
        names = {"31011": "수원시 장안구", "31012": "수원시 권선구", "11010": "종로구", "23010": "중구", "11": "서울특별시"}
        by_unit, unmatched = D.unit_rows(names, self.FakeUnits())
        self.assertEqual(sorted(by_unit["41110"]), ["31011", "31012"])
        self.assertEqual(by_unit["11110"], ["11010"])
        self.assertEqual(unmatched, ["23010 중구"])

    def test_whole_province_cities_take_every_row(self):
        names = {"23010": "중구", "23040": "연수구", "31011": "수원시 장안구", "24010": "동구", "36010": "목포시"}
        self.assertEqual(sorted(D.city_rows({"id": "28000"}, names, {})), ["23010", "23040"])  # unmatched rows too
        self.assertEqual(D.city_rows({"id": "29000"}, names, {}), ["24010"])  # Gwangju: statistics province 24
        self.assertEqual(D.city_rows({"id": "41110", "counties": ["41110"]}, names, {"41110": ["31011"]}), ["31011"])


class RuleTest(unittest.TestCase):
    def setUp(self):
        self.m = D.Metrics(sgis())

    def test_broad_district_with_lower_bound(self):
        ds = D.evaluate(self.m, ["11010", "11020"], 100000)
        iz = next(d for d in ds if d["id"] == "industrial_zone")
        self.assertEqual(iz["via"], "broad")
        self.assertEqual(iz["sub"], "C30")
        self.assertTrue(iz["lower_bound"])
        self.assertEqual(iz["suppressed"], 1)

    def test_specialty_district(self):
        ds = D.evaluate(self.m, ["21010"], 50000, wet=False)
        iz = next(d for d in ds if d["id"] == "industrial_zone")
        self.assertEqual(iz["via"], "specialty")
        self.assertEqual(iz["sub"], "C261")
        self.assertLess(iz["lq"], D.MIN_LQ)

    def test_specialty_needs_min_jobs(self):
        sg = sgis()
        sg["workers"]["C261"]["21010"] = 400
        ds = D.evaluate(D.Metrics(sg), ["21010"], 50000, wet=False)
        self.assertNotIn("industrial_zone", [d["id"] for d in ds])

    def test_solar_owners_make_no_power_town(self):
        ds = D.evaluate(self.m, ["21010"], 50000, wet=False)
        self.assertNotIn("aqueduct", [d["id"] for d in ds])

    def test_harbor_needs_water(self):
        self.assertIn("harbor", [d["id"] for d in D.evaluate(self.m, ["21010"], 50000, wet=True)])
        self.assertNotIn("harbor", [d["id"] for d in D.evaluate(self.m, ["21010"], 50000, wet=False)])

    def test_ranked_by_strength_and_capped(self):
        ds = D.evaluate(self.m, ["11010", "11020"], 100000)
        self.assertEqual([d["strength"] for d in ds], sorted((d["strength"] for d in ds), reverse=True))
        self.assertLessEqual(len(ds), D.MAX_PER_CITY)

    def test_badges(self):
        ds = D.evaluate(self.m, ["11010", "11020"], 100000)
        b = D.badge_for(ds[0])
        self.assertEqual((b["district"], b["basis"]), (ds[0]["id"], "sgis"))
        self.assertIsNone(D.badge_for(None))
        best = {"id": "industrial_zone", "lq": 1.4, "sub": "C30", "sub_lq": 7.0}
        self.assertEqual(D.badge_for(best)["label"], "Motor city")
        self.assertEqual(D.badge_for(dict(best, sub_lq=2.0))["label"], "Factory town")
        gov = {"id": "government_plaza", "lq": 3.0, "sub": "O842", "sub_lq": 5.0}
        self.assertEqual(D.badge_for(gov, capital=True)["label"], "Capital city")
        self.assertEqual(D.badge_for(gov)["label"], "Government town")
        lb = D.badge_for(dict(best, sub_lower_bound=True))
        self.assertIn("≥7.0×", lb["text"])

    def test_one_vocabulary_of_nicknames(self):
        for d in D.CATALOG:
            label = d["badge"]["label"]
            self.assertNotRegex(label, r"(al|ic|ary)$", d["id"])  # no bare adjectives ('Industrial')
            self.assertIn(" ", label)

    def test_every_code_has_a_title_and_no_defence(self):
        for d in D.CATALOG:
            for code in d["ksic"] + list(d["sub"]):
                self.assertIn(code, D.TITLES)
        self.assertNotIn("O843", D.BY_ID["government_plaza"]["ksic"])
        self.assertNotIn("encampment", D.IDS)

    def test_extreme_district_names_the_badge(self):
        ds = [{"id": "industrial_zone", "lq": 1.6, "share": 0.13, "strength": 13245},
              {"id": "aerodrome", "lq": 13.0, "share": 0.047, "strength": 11693},
              {"id": "campus", "lq": 3.0, "share": 0.028, "strength": 5730}]
        self.assertEqual(D.badge_district(ds)["id"], "aerodrome")
        ds[1]["share"] = 0.02  # extreme but small: the strongest district stays
        self.assertEqual(D.badge_district(ds)["id"], "industrial_zone")
        self.assertIsNone(D.badge_district([]))


class CheckTest(unittest.TestCase):
    def doc(self):
        m = D.Metrics(sgis())
        ds = D.evaluate(m, ["11010", "11020"], 100000)
        return {"version": 1, "vintage": "v", "year": 2024, "sources": ["sgis"], "rule": {"text": D.RULE_TEXT},
                "catalog": [dict(x) for x in D.CATALOG], "industries": {"C30": {"title": "x", "us_emp": 6000}},
                "national": {"emp": 1_000_000},
                "cities": {"A": {"emp": 100000, "rows": 2, "top": [{"ksic": "C30", "emp": 6000, "lq": 10.0}],
                                 "districts": ds, "badge": D.badge_for(ds[0])},
                           "B": None},
                "counties": {}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "districts.json").write_text(json.dumps(doc), encoding="utf-8")
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities), encoding="utf-8")
            return D.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "A"}, {"id": "B"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        cases = {
            "badge": lambda d: d["cities"]["A"].update(badge=None),
            "badge district": lambda d: d["cities"]["A"]["badge"].update(district="spaceport"),
            "lower_bound": lambda d: d["cities"]["A"]["districts"][0].update(lower_bound=False, suppressed=3),
            "unknown": lambda d: d["cities"]["A"]["districts"].append({"id": "spaceport", "emp": 1}),
            "catalog": lambda d: d["catalog"].pop(),
            "top": lambda d: d["cities"]["A"]["top"].append({"ksic": "Z99"}),
        }
        for what, change in cases.items():
            d = self.doc()
            change(d)
            with self.subTest(what=what):
                self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)), what)
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(self.doc(), [{"id": "A"}, {"id": "C"}])))


if __name__ == "__main__":
    unittest.main()

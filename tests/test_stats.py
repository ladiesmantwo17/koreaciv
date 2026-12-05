"""Matching KOSIS rows to the map's 2026 provinces and si-gun-gu units (pipeline/build/stats.py)."""

import unittest

from pipeline.build.stats import STATS_SIDO, Totals, Units, _general_district, by_province
from pipeline.sources.korea_boundaries import PROVINCES

COUNTIES = [
    {"geoid": "11110", "name": "종로구", "state_fips": "11"},
    {"geoid": "11140", "name": "중구", "state_fips": "11"},
    {"geoid": "26110", "name": "중구", "state_fips": "26"},
    {"geoid": "27720", "name": "군위군", "state_fips": "27"},
    {"geoid": "36110", "name": "세종특별자치시", "state_fips": "36"},
    {"geoid": "43110", "name": "청주시", "state_fips": "43"},
    {"geoid": "12210", "name": "동구", "state_fips": "12"},
    {"geoid": "12110", "name": "목포시", "state_fips": "12"},
]


class UnitsTest(unittest.TestCase):
    def setUp(self):
        self.units = Units(COUNTIES)

    def test_name_within_province(self):
        self.assertEqual(self.units.match("11", "중구"), "11140")
        self.assertEqual(self.units.match("26", "중구"), "26110")

    def test_table_spellings(self):
        self.assertEqual(self.units.match("11", "서울 종로구"), "11110", "Regional Employment Survey: '서울 종로구'")
        self.assertEqual(self.units.match("43", "통합청주시"), "43110", "GRDP: '통합청주시'")
        self.assertEqual(self.units.match("36", "세종시"), "36110", "a one-unit province matches any spelling")

    def test_unit_that_changed_province(self):
        self.assertEqual(self.units.match("47", "군위군"), "27720", "Gunwi was in Gyeongbuk until 2023")
        self.assertIn("군위군 (47 → 27)", self.units.moved)

    def test_ambiguous_or_unknown_names_do_not_match(self):
        self.assertIsNone(self.units.match("28", "중구"), "Incheon's pre-2026 Jung-gu: several 중구 elsewhere")
        self.assertIsNone(self.units.match("28", "남구"))


class TotalsTest(unittest.TestCase):
    def test_sums_follow_the_matched_unit_province_and_skip_missing(self):
        units = Units(COUNTIES)
        t = Totals("test")
        t.add(units, "47", "군위군", 20)  # counts for Daegu (27), today's border
        t.add(units, "12", "동구", 100)
        t.add(units, "12", "목포시", 50)
        t.add(units, "28", "중구", 7)  # unmatched: province total only
        t.add(units, "11", "중구", None)
        self.assertEqual(t.provinces, {"27": 20, "12": 150, "28": 7})
        self.assertEqual(t.units, {"27720": 20, "12210": 100, "12110": 50})
        self.assertEqual(t.nation(), 177)
        self.assertEqual(t.unmatched, ["28 중구"])
        self.assertEqual(t.missing, ["11 중구"])

    def test_fill_uses_the_province_total_where_no_row_matched(self):
        units = Units(COUNTIES)
        t = Totals("test")
        t.add(units, "11", "종로구", 5)
        t.fill(units, {"11": 999, "36": 40})
        self.assertEqual(t.provinces["11"], 5, "a province with rows keeps its sum")
        self.assertEqual(t.provinces["36"], 40)
        self.assertEqual(t.units["36110"], 40)


class CodesTest(unittest.TestCase):
    def test_statistics_codes_cover_every_province(self):
        self.assertEqual(set(STATS_SIDO.values()), set(PROVINCES))

    def test_gwangju_and_jeonnam_are_summed(self):
        rows = [{"code": "24", "gdp": 50}, {"code": "36", "gdp": 100}, {"code": "29", "gdp": 7}, {"code": "00", "gdp": 1}]
        self.assertEqual(by_province(rows, "gdp"), {"12": 150, "36": 7})

    def test_general_districts(self):
        rows = {"41110": {"name": "수원시"}, "41111": {"name": "장안구"}, "28185": {"name": "연수구"}}
        self.assertTrue(_general_district("41111", rows))
        self.assertFalse(_general_district("28185", rows), "autonomous district: no 28180 city row")
        self.assertFalse(_general_district("41110", rows))


if __name__ == "__main__":
    unittest.main()

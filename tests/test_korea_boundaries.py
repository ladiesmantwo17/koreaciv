import unittest

from pipeline.sources.korea_boundaries import unit_of


class UnitOfTest(unittest.TestCase):
    def test_general_districts_fold_into_their_city(self):
        self.assertEqual(unit_of("41111", "수원시장안구"), ("41110", "수원시"))
        self.assertEqual(unit_of("48129", "창원시진해구"), ("48120", "창원시"))
        self.assertEqual(unit_of("52113", "전주시덕진구"), ("52110", "전주시"))

    def test_autonomous_districts_keep_their_code(self):
        # Codes with a non-zero last digit, which a code-only rule would wrongly fold.
        self.assertEqual(unit_of("28185", "연수구"), ("28185", "연수구"))
        self.assertEqual(unit_of("28177", "미추홀구"), ("28177", "미추홀구"))
        self.assertEqual(unit_of("12210", "동구"), ("12210", "동구"))

    def test_cities_and_counties_keep_their_code(self):
        self.assertEqual(unit_of("41110", "수원시"), ("41110", "수원시"))
        self.assertEqual(unit_of("27720", "군위군"), ("27720", "군위군"))


if __name__ == "__main__":
    unittest.main()

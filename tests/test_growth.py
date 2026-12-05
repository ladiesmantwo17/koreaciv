"""Population growth (pipeline/build/growth.py)."""

import unittest

from pipeline.build import growth


class RateTest(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(growth.rate(110, 100), 0.1)
        self.assertEqual(growth.rate(95, 100), -0.05)
        self.assertIsNone(growth.rate(None, 100))
        self.assertIsNone(growth.rate(100, 0))
        self.assertEqual(growth.rate(125.3, 100), 0.253, "Korean new towns (Yangju) really grow this fast")
        self.assertIsNone(growth.rate(151, 100), "more than 50% is an artefact, not growth")
        self.assertIsNone(growth.rate(49, 100))

    def test_growth_uses_the_baseline_and_end_year(self):
        pop = {"2020": 90, str(growth.BASELINE_YEAR): 100, "2025": 104}
        self.assertEqual(growth.growth(pop, 2025), 0.04)
        self.assertIsNone(growth.growth(pop, 2026), "no estimate for the end year")
        self.assertIsNone(growth.growth({"2025": 104}, 2025), "no baseline")


if __name__ == "__main__":
    unittest.main()

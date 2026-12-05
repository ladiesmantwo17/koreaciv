"""gutiles builder: one distinct hex per unit, the real arrangement kept, outliers pulled in, and check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import gutiles as G


class LayoutTest(unittest.TestCase):
    def grid(self):
        # a 4×3 block of units 5 km apart (y grows southward, as on the map)
        return {f"u{i}{j}": (i * 5.0, j * 5.0) for i in range(4) for j in range(3)}

    def test_one_distinct_hex_each(self):
        lay = G.layout(self.grid())
        self.assertEqual(len(set(lay.values())), len(lay))
        self.assertEqual(min(q for q, _ in lay.values()), 0)
        self.assertEqual(min(r for _, r in lay.values()), 0)

    def test_north_stays_north_and_west_stays_west(self):
        lay = G.layout(self.grid())
        self.assertLess(lay["u00"][1], lay["u02"][1])  # rows follow y
        x = lambda u: lay[u][0] + lay[u][1] / 2  # noqa: E731
        self.assertLess(x("u01"), x("u31"))

    def test_outlier_is_pulled_in(self):
        pts = self.grid()
        pts["island"] = (-200.0, 5.0)
        lay = G.layout(pts)
        x = lambda u: lay[u][0] + lay[u][1] / 2  # noqa: E731
        self.assertLess(x("island"), x("u01"))  # still to the west
        self.assertLessEqual(x("u31") - x("island"), 7)  # but not 40 hexes away

    def test_single_unit(self):
        self.assertEqual(G.layout({"a": (1.0, 2.0)}), {"a": (0, 0)})

    def test_nearest_hex_round_trip(self):
        for q, r in [(0, 0), (2, -1), (-3, 4), (5, 5)]:
            self.assertEqual(G.nearest_hex(*G.hex_xy(q, r, 3.0), 3.0), (q, r))


class CheckTest(unittest.TestCase):
    def run_check(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "gutiles.json").write_text(json.dumps(doc), encoding="utf-8")
            return G.check(Path(tmp))

    def test_check(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])
        ok = {"cities": {"1": [{"geoid": "a", "q": 0, "r": 0}, {"geoid": "b", "q": 1, "r": 0}]}}
        self.assertEqual([lv for lv, _ in self.run_check(ok)], ["PASS"])
        ok["cities"]["1"][1]["q"] = 0
        self.assertIn("FAIL", [lv for lv, _ in self.run_check(ok)])


if __name__ == "__main__":
    unittest.main()

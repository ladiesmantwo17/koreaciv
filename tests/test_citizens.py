"""citizens builder: field arithmetic, largest-remainder figures, null rows, withheld cells, specialists, check()."""

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.build import citizens as C


def rec(scale=1.0, occupations=None, drop=()):
    """A synthetic record with every citizen table field (kosis_citizens fields and a _units age distribution)."""
    occ = occupations or {"executive": 30, "clerk": 15, "service": 20, "farmer": 5, "maker": 20, "builder": 10}
    r = {k: v * scale for k, v in occ.items()}
    r["age_dist"] = [2 * scale] * 101  # 18 / 17 / 30 / 36 years in the four bands
    commute = {"T101": 13, "T102": 1, "T103": 50, "T104": 5, "T105": 10, "T106": 2, "T107": 1, "T108": 10,
               "T109": 1, "T110": 1, "T111": 0, "T120": 1, "T300": 5}
    r.update({f"commute_{k}": v * scale for k, v in commute.items()})
    r["commute_T000"] = 100 * scale
    edu = {"T90": 2, "T20": 4, "T30": 4, "T40": 30, "T50": 15, "T60": 35, "T61": 30, "T70": 8, "T80": 2}
    r.update({f"edu_{k}": v * scale for k, v in edu.items()})
    r["edu_T10"] = 100 * scale
    hh = {"T6010": 36, "T2021": 18, "T3021": 25, "T3031": 2, "T3041": 7, "T4011": 2, "T5010": 0.5}
    r.update({f"hh_{k}": v * scale for k, v in hh.items()})
    r["hh_T1010"] = 100 * scale
    for prefix in drop:
        for k in [k for k in r if k.startswith(prefix) or (prefix == "occupation" and k in occ)]:
            del r[k]
    return r


class LargestRemainderTest(unittest.TestCase):
    def test_sums_exactly(self):
        for vals in ({"a": 1, "b": 1, "c": 1}, {"a": 0.2, "b": 0.3, "c": 99.5}, {"a": 7, "b": 0, "c": 13}):
            for n in (1, 10, 20):
                self.assertEqual(sum(C.largest_remainder(vals, n).values()), n)

    def test_proportional_and_deterministic(self):
        self.assertEqual(C.largest_remainder({"a": 50, "b": 30, "c": 20}, 10), {"a": 5, "b": 3, "c": 2})
        # three equal remainders, one seat: the earliest key wins
        self.assertEqual(C.largest_remainder({"a": 1, "b": 1, "c": 1}, 1), {"a": 1, "b": 0, "c": 0})

    def test_zero_and_negative(self):
        self.assertEqual(C.largest_remainder({"a": 0, "b": 0}, 10), {"a": 0, "b": 0})
        self.assertEqual(C.largest_remainder({"a": -5, "b": 5}, 4), {"a": 0, "b": 4})


class RowTest(unittest.TestCase):
    def test_workforce(self):
        w = C.row(rec(), "workforce")
        self.assertEqual(w["counts"]["executive"], 30)
        self.assertEqual(w["total"], 100)  # the sum of the groups
        self.assertEqual(sum(w["figures"].values()), 20)

    def test_other_rows(self):
        r = rec()
        age = C.row(r, "age")
        self.assertEqual(age["counts"], {"child": 36, "young": 34, "midlife": 60, "elder": 72})
        self.assertEqual(sum(age["figures"].values()), 10)
        self.assertEqual(age["median"], 50.5)
        com = C.row(r, "commute")
        self.assertEqual(com["counts"], {"car": 55, "bus": 13, "rail": 11, "multi": 5, "walk": 13, "other": 3})
        self.assertEqual(com["total"], 100)
        edu = C.row(r, "education")
        self.assertNotIn("figures", edu)
        self.assertEqual(edu["counts"]["some_college"], 15 + 35 - 30)
        self.assertEqual(sum(edu["counts"].values()), edu["total"])
        self.assertAlmostEqual(edu["bachelors_plus"], 0.40)
        hh = C.row(r, "households")
        self.assertEqual(hh["counts"]["single_parent"], 9)
        self.assertEqual(hh["counts"]["other_household"], round(100 - 36 - 18 - 25 - 9 - 2.5))
        self.assertEqual(hh["one_person"], 0.36)

    def test_withheld_cells_use_the_sum_of_parts(self):
        r = rec()
        r["commute_T109"] = 0  # 'X': withheld, counted as 0
        r["x_commute"] = 1
        com = C.row(r, "commute")
        self.assertEqual(com["withheld"], 1)
        self.assertEqual(com["total"], sum(com["counts"].values()))
        self.assertNotIn("withheld", C.row(rec(), "commute"))

    def test_missing_table_is_null_not_zero(self):
        r = rec(drop=["occupation"])
        self.assertIsNone(C.row(r, "workforce"))
        full = C.full_row(r, None)
        self.assertIsNone(full["workforce"])
        self.assertIsNotNone(full["age"])
        self.assertIsNone(C.row(rec(drop=["hh_T3031"]), "households"))
        self.assertIsNone(C.full_row(None, None))
        self.assertIsNone(C.full_row({}, None))

    def test_specialists(self):
        nat = C.full_row(rec(), None)
        city = C.full_row(rec(occupations={"executive": 30, "clerk": 15, "service": 20, "farmer": 25, "maker": 4,
                                           "builder": 10}), nat)
        sp = city["specialists"]
        self.assertEqual(sp[0]["key"], "farmer")
        self.assertGreaterEqual(sp[0]["ratio"], C.SPECIALIST_HIGH)
        self.assertTrue(any(s["key"] == "maker" and s["ratio"] <= C.SPECIALIST_LOW for s in sp))
        highs = [s for s in sp if s["ratio"] >= 1]
        self.assertEqual(highs, sorted(highs, key=lambda s: -s["ratio"]))


class CheckTest(unittest.TestCase):
    def doc(self):
        nat = C.full_row(rec(), None)
        groups = {n: [{k: v for k, v in g.items() if not k.startswith("_")} for g in gs] for n, gs in C.GROUPS.items()}
        return {"version": 1, "vintage": "census 2025", "year": 2025, "sources": ["kosis_citizens"],
                "figures": dict(C.FIGURES), "groups": groups, "national": nat,
                "cities": {"1": C.full_row(rec(2), nat), "2": None}}

    def run_check(self, doc, cities=None):
        with tempfile.TemporaryDirectory() as tmp:
            if doc is not None:
                (Path(tmp) / "citizens.json").write_text(json.dumps(doc), encoding="utf-8")
            if cities is not None:
                (Path(tmp) / "cities.json").write_text(json.dumps(cities), encoding="utf-8")
            return C.check(Path(tmp))

    def test_missing_file_is_a_note(self):
        self.assertEqual([lv for lv, _ in self.run_check(None)], ["NOTE"])

    def test_valid(self):
        lines = self.run_check(self.doc(), [{"id": "1"}, {"id": "2"}])
        self.assertFalse([m for lv, m in lines if lv == "FAIL"], lines)

    def test_violations(self):
        d = self.doc()
        d["cities"]["1"]["workforce"]["figures"]["clerk"] += 1
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)))
        d = self.doc()
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d, [{"id": "1"}, {"id": "3"}])))
        d = self.doc()
        d["groups"]["age"].pop()
        self.assertTrue(any(lv == "FAIL" for lv, _ in self.run_check(d)))


if __name__ == "__main__":
    unittest.main()

"""Покрытие проверяется только на выбранной части тела."""
from test_contact import SceneTests


class GarmentTests(SceneTests):
    script = "garment_check.py"
    pair = ("Манекен", "Накидка", "--group", "Спина", "--reach", ".25", "--clearance", ".0625")

    def test_world_distance_and_partial_coverage(self):
        report = self.report("0-4", *self.pair, code=4)
        self.assertEqual(report["violations"], 4)
        rows = report["results"]
        self.assertEqual([row["probes"] for row in rows], [
            {"outward": 3}, {"inward": 3}, {"close": 3}, {"miss": 3}, {"outward": 2, "miss": 1}])
        self.assertAlmostEqual(rows[1]["examples"]["inward"]["inner"], .125)
        self.assertEqual(rows[4]["examples"]["miss"]["vertex"], 0)

    def test_missing_group_and_limits(self):
        self.run_cli("0", *self.pair, "--reach", ".01", code=2)
        self.run_cli("0", *self.pair, "--group", "Нет", code=3)

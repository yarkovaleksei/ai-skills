"""Ожидаемые расстояния заданы локальным смещением и масштабом настила."""
import shlex
import subprocess

from test_contact import SceneTests


class JointTests(SceneTests):
    script = "joint.py"
    pair = ("Настил", "Стойка", "--faces", "0", "4")

    def test_signed_gap_and_fit(self):
        report = self.report("0-2", *self.pair, "--allow", "-0.03125", "0", code=4)
        self.assertEqual((report["unit_system"], report["units"]), ("METRIC", "BU"))
        self.assertAlmostEqual(report["scale_length"], .01)
        self.assertEqual(report["violations"], 1)
        rows = report["results"]
        self.assertEqual([r["status"] for r in rows], ["measured", "mismatch", "measured"])
        for row, expected in zip(rows, [0, .125, -.03125]):
            self.assertAlmostEqual(row["gap"], expected, delta=1e-5)
        replay = subprocess.run(shlex.split(report["repeat"]), text=True, capture_output=True)
        self.assertEqual(replay.returncode, 4)
        self.assertIn("1 нарушение", replay.stdout)
        reverse = self.report("1", "Стойка", "Настил", "--faces", "4", "0")
        self.assertAlmostEqual(reverse["results"][0]["gap"], .125, delta=1e-5)
        self.assertIsNone(reverse["violations"])

    def test_edges_orientation_and_invalid_geometry(self):
        rows = self.report("3-6", *self.pair, code=3)["results"]
        self.assertEqual([r["status"] for r in rows], ["apart", "apart", "misaligned", "skipped"])
        self.assertFalse(any("gap" in r for r in rows))
        top = self.report("0", "Настил", "Стойка", "--faces", "0", "5")
        self.assertEqual(top["counts"], {"misaligned": 1})
        bent = self.report("0", "Настил", "Изгиб", "--faces", "0", "0", code=3)
        self.assertIn("не плоская", bent["results"][0]["reason"])
        strict = self.report("3-6", *self.pair, "--allow", "0", "0", code=3)
        self.assertEqual(strict["violations"], 3)
        self.run_cli("0", *self.pair, "--allow", "1", "0", code=2)
        self.run_cli("0", *self.pair, "--allow", "nan", "0", code=2)
        self.assertEqual(self.report("0", "Настил", "Стойка", "--faces", "0", "9", code=3)["checked"], 0)

"""Движение относительно площадки и границы сравнения соседних кадров."""
import shlex
import subprocess

from test_contact import SceneTests


class SupportTests(SceneTests):
    script = "support.py"
    deck = ("Стопа.001", "--band", ".01", "--support", "0", "Тележка")

    def test_moving_plane_slip_lift_and_shots(self):
        report = self.report("0-6", *self.deck, "--max-shift", ".1", code=4)
        rows = report["results"]
        self.assertEqual([r["shot_start"] for r in rows], [0, 0, 2, 2, 2, 2, 6])
        self.assertEqual([r["status"] for r in rows],
                         ["start", "measured", "start", "exceeded", "away", "start", "start"])
        self.assertAlmostEqual(rows[1]["shift"], 0, delta=1e-5)
        self.assertAlmostEqual(rows[3]["shift"], .5, delta=1e-5)
        self.assertAlmostEqual(rows[4]["bottom"], .1, delta=1e-5)
        self.assertEqual((report["compared"], report["violations"]), (2, 1))
        replay = subprocess.run(shlex.split(report["repeat"]), text=True, capture_output=True)
        self.assertEqual(replay.returncode, 4)
        self.assertIn("превышение", replay.stdout)
        observed = self.report("2-3", "Стопа.001", "--band", ".01", "--support", "2", "Тележка")
        self.assertIsNone(observed["violations"])
        self.assertAlmostEqual(observed["results"][1]["shift"], .5, delta=1e-5)

    def test_change_and_cut(self):
        report = self.report("0-3", *self.deck, "--support", "1", "Прицеп", "--cuts", "3")
        self.assertEqual(report["compared"], 0)
        self.assertEqual([r["shot_start"] for r in report["results"]], [0, 0, 2, 3])
        self.assertEqual(report["results"][1]["support"], "Прицеп")
        self.assertAlmostEqual(report["results"][1]["center_xy"][0], -2, delta=1e-5)

    def test_skipped_and_bad_arguments(self):
        report = self.report("2-5", "Секция", "--band", "0", code=3)
        self.assertEqual([r["status"] for r in report["results"]], ["start", "skipped", "start", "measured"])
        self.assertEqual([r["shot_start"] for r in report["results"]], [2, None, 4, 4])
        self.assertEqual(report["compared"], 1)
        self.run_cli("0-1", "Секция", "--band", "nan", code=2)
        self.run_cli("0-1", "Секция", "--band", "0", "--support", "1", "Ось", code=2)

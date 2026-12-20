"""Проверки рамки камеры, склеек и первых попаданий на известной геометрии."""
import shlex
import subprocess

from test_contact import SceneTests


class FramingTests(SceneTests):
    script = "framing.py"

    def test_camera_switch_cut_and_obstacle(self):
        report = self.report("0-2", "Метка", "--cuts", "1")
        self.assertEqual(report["checked"], 3)
        self.assertEqual(report["counts"], {"inside": 3})
        rows = report["results"]
        self.assertEqual([r["camera"] for r in rows], ["Общая", "Общая", "Деталь"])
        self.assertEqual([r["shot_start"] for r in rows], [0, 1, 2])
        self.assertEqual(rows[0]["bounds"], [.5625, .375, .6875, .625])
        self.assertEqual(rows[0]["bounds"], rows[1]["bounds"])
        self.assertEqual(rows[2]["bounds"], [.125, .25, .375, .75])
        # На 2 параллельные лучи идут через X ≈ 100.83 и 101.17.
        # Щит заканчивается на X = 100.9 и закрывает только левую точку.
        for row, names in zip(rows, [["Метка", "Метка"], ["Щит", "Щит"], ["Щит", "Метка"]]):
            rays = sorted(row["rays"], key=lambda ray: ray["uv"][0])
            self.assertEqual([ray["first"] for ray in rays], names)
        uncut = self.report("0-2", "Метка")
        self.assertEqual([r["shot_start"] for r in uncut["results"]], [0, 0, 2])
        replay = subprocess.run(shlex.split(report["repeat"]), text=True, capture_output=True, check=True)
        self.assertIn("План с 1 · Общая", replay.stdout)
        self.assertIn("План с 2 · Деталь", replay.stdout)

    def test_frame_and_depth(self):
        for name, status, issues in (
            ("Край", "partial", ["right"]), ("Справа", "outside", ["right"]),
            ("Части", "outside", ["left", "right"]), ("Позади", "behind", ["behind"]),
            ("Фон", "clipped", ["far_clip"]), ("Перед срезом", "clipped", ["near_clip"]),
            ("Срез", "partial", ["behind", "near_clip"]),
            ("Полотно", "partial", ["left", "bottom", "right", "top"]),
        ):
            with self.subTest(name=name):
                row, = self.report("0", name)["results"]
                self.assertEqual((row["status"], row["issues"]), (status, issues))
                self.assertEqual(bool(row["rays"]), status == "partial")
                self.assertEqual(row["bounds"] is None, status in {"clipped", "behind"})

    def test_missing_geometry_and_bad_cut(self):
        report = self.report("0-2", "Секция", code=3)
        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["results"][1]["status"], "skipped")
        self.assertIn("внутри диапазона", self.run_cli("0", "Метка", "--cuts", "1", code=2))

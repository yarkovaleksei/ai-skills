"""Проверки через фоновый Blender. Ожидания заданы геометрией fixture.py."""
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BLENDER = ["blender", "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "2", "-P"]


class SceneTests(unittest.TestCase):
    script = "contact.py"

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.scene = Path(temp.name) / "Проверка пары.blend"
        subprocess.run([*BLENDER, ROOT / "tests/fixture.py", "--", cls.scene], check=True)
        cls.input_file = cls.scene
        cls.original = cls.scene.read_bytes()

    def tearDown(self):
        # В файле есть посторонняя декорация с общим для двух объектов материалом.
        self.assertEqual(self.original, self.scene.read_bytes())

    def run_cli(self, *args, code=0):
        proc = subprocess.run([*BLENDER, ROOT / "scripts" / self.script, "--", self.input_file, *args],
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode, code, proc.stdout)
        return proc.stdout

    def report(self, *args, code=0):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            self.run_cli(*args, "--json", path, code=code)
            data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["exit_code"], code)
        return data


class ContactTests(SceneTests):
    def test_world_space_and_order(self):
        data = self.report("0-2", "Плита", "Клин")
        self.assertEqual((data["requested"], data["checked"]), (3, 3))
        self.assertIsNone(data["violations"])
        rows = data["results"]
        self.assertEqual(rows, self.report("0-2", "Клин", "Плита")["results"])
        self.assertEqual([r["frame"] for r in rows], [0, 1, 2])
        self.assertEqual([r["status"] for r in rows], ["not_found", "possible_touch", "crossing"])
        self.assertEqual(rows[0]["gap_axis"], "Y")
        self.assertAlmostEqual(rows[0]["gap_lower_bound"], .125, delta=1e-5)
        self.assertEqual(rows[2]["edge_object"], "Клин")
        x, y, z = rows[2]["point_world"]
        self.assertAlmostEqual(abs(x - 3), .2, delta=1e-5)
        self.assertAlmostEqual(y, 4, delta=1e-5)
        self.assertAlmostEqual(z, 5, delta=1e-5)

    def test_details_follow_selected_object(self):
        rows = self.report("0-2", "Клин", "Плита", "--details")["results"]
        self.assertAlmostEqual(rows[0]["distance_upper_bound"], .125, delta=1e-5)
        self.assertAlmostEqual(rows[1]["distance_upper_bound"], 0, delta=1e-5)
        self.assertEqual([r["group"] for r in rows[2]["regions"]], ["Конец"])
        reverse, = self.report("2", "Плита", "Клин", "--details")["results"]
        self.assertEqual(reverse["point_world"], rows[2]["point_world"])
        self.assertIsNone(reverse["regions"][0]["group"])

    def test_only_second_mesh_has_crossing_edges(self):
        data = self.report("0-2", "Барьер", "Клин", code=3)
        collapsed, _, hit = data["results"]
        self.assertEqual(collapsed["status"], "skipped")
        self.assertIn("площади", collapsed["reason"])
        self.assertEqual(hit["status"], "crossing")
        self.assertEqual((hit["edge_object"], hit["face_object"]), ("Клин", "Барьер"))

    def test_boundaries_and_containment(self):
        for a, b, status in [
            ("Плита", "Ребро", "possible_touch"),
            ("Наклон", "Плита", "possible_touch"),
            ("Сечение A", "Сечение B", "uncertain"),
            ("Внутри", "Оболочка", "not_found"),
        ]:
            with self.subTest(a=a, b=b):
                row, = self.report("0", a, b, "--forbid-crossing")["results"]
                self.assertEqual(row, {"frame": 0, "status": status})

    def test_replay_violation(self):
        data = self.report("2", "Клин", "Плита", "--forbid-crossing", code=4)
        self.assertEqual(data["violations"], 1)
        replay = subprocess.run(shlex.split(data["repeat"]), text=True, capture_output=True)
        self.assertEqual(replay.returncode, 4)
        self.assertIn("2 пересечение XYZ", replay.stdout)

    def test_modifier_and_partial_coverage(self):
        data = self.report("0-2", "Секция", "Оболочка", "--forbid-crossing", code=3)
        self.assertEqual((data["requested"], data["checked"], data["violations"]), (3, 2, 2))
        self.assertEqual([r["status"] for r in data["results"]], ["crossing", "skipped", "crossing"])
        self.assertIn("Секция", data["results"][1]["reason"])
        self.assertEqual(self.report("1", "Пусто", "Клин", code=3)["checked"], 0)

    def test_invalid_input(self):
        for frames, name, reason in [
            ("0", "Нет", "нет объекта"), ("0", "Клин", "разных"),
            ("0", "Ось", "EMPTY"), ("2-0", "Плита", "Допустимые"),
            ("7", "Плита", "Допустимые"), ("0-", "Плита", "диапазон"),
        ]:
            with self.subTest(frames=frames, name=name):
                self.assertIn(reason, self.run_cli(frames, "Клин", name, code=2))
        self.run_cli("2", "Клин", "Плита", "--json", self.scene, code=2)

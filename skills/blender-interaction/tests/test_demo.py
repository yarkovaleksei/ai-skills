"""Запуск без соседних скиллов и повторное открытие результата."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BLENDER = ["blender", "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "2"]


class DemoTests(unittest.TestCase):
    def run_blender(self, *args, error=False):
        result = subprocess.run([*BLENDER, *args], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        self.assertEqual(result.returncode, 2 if error else 0, result.stdout)
        return result.stdout

    def check_sides(self, *options):
        with tempfile.TemporaryDirectory() as directory:
            for side in ("right", "left"):
                with self.subTest(side=side):
                    path = Path(directory) / f"Проба хвата {side}.blend"
                    self.run_blender("-P", ROOT / "scripts/demo.py", "--", path, *options, "--side", side)
                    original = path.read_bytes()
                    self.run_blender(path, "-P", ROOT / "tests/verify.py", "--", *options, side)
                    self.assertEqual(path.read_bytes(), original)

    def test_both_sides(self):
        self.check_sides()

    def test_umbrella(self):
        self.check_sides("--umbrella")

    def test_bundle(self):
        self.check_sides("--bundle")

    def test_coins(self):
        self.check_sides("--coins")

    def test_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Пример.blend"
            path.write_bytes(b"existing")
            output = self.run_blender("-P", ROOT / "scripts/demo.py", "--", path, error=True)
            self.assertIn("Нужен новый файл", output)
            self.assertEqual(path.read_bytes(), b"existing")

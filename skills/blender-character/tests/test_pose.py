"""Проверка самостоятельного запуска и защиты исходников."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "scripts/demo.py"


class PoseTests(unittest.TestCase):
    def blender(self, *args, error=False):
        result = subprocess.run(["blender", "-b", "--factory-startup", "--disable-autoexec",
                                 "--python-exit-code", "2", *args],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(result.returncode, 2 if error else 0, result.stdout)
        return result.stdout

    def check_model(self, model):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Проверка поз.blend"
            self.blender("-P", DEMO, "--", model, path)
            original = path.read_bytes()
            log = self.blender(path, "-P", ROOT / "tests/verify.py", "--", model)
            self.assertEqual(log.count("ошибка="), 8, log)
            self.assertEqual(path.read_bytes(), original)

    def test_biped(self):
        self.check_model("biped")

    def test_quadruped(self):
        self.check_model("quadruped")

    def test_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Исходник.blend"
            path.write_bytes(b"existing")
            log = self.blender("-P", DEMO, "--", "biped", path, error=True)
            self.assertIn("Нужен новый файл", log)
            self.assertEqual(path.read_bytes(), b"existing")

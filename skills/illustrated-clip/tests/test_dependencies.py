"""Проверки первого запуска без системных установок, модели и сети."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class DependencyTest(unittest.TestCase):
    def test_without_python(self):
        with tempfile.TemporaryDirectory() as empty:
            result = subprocess.run(["/bin/sh", SCRIPTS / "check.sh"], env={"PATH": empty},
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("apt install python3", result.stdout)

    def test_without_packages(self):
        # -S убирает site-packages. Справка и диагностика должны работать
        # до установки Pillow и NumPy, включая отдельный режим монтажа.
        for script in ("clip", "upscale", "audit", "project", "stream"):
            subprocess.run([sys.executable, "-B", "-S", SCRIPTS / (script + ".py"), "--help"],
                           check=True, capture_output=True)
        result = subprocess.run([sys.executable, "-B", "-S", SCRIPTS / "doctor.py", "plan"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("python3-pil", result.stdout)
        self.assertNotIn("x4plus", result.stdout)

    def test_model_pair_and_priority(self):
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            import upscale
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
            root = Path(temp)
            installed = root / "models"
            other = root / "Мои модели"
            installed.mkdir()
            other.mkdir()
            binary = root / upscale.ENGINE
            for suffix in ("param", "bin"):
                (installed / f"realesrgan-x4plus.{suffix}").write_bytes(b"test")
            self.assertEqual(upscale.model_path("x4plus", binary), installed)
            os.environ["REALESRGAN_MODELS"] = str(other)
            (other / "realesrgan-x4plus.param").write_bytes(b"test")
            (other / "realesrgan-x4plus-anime.bin").write_bytes(b"test")
            weights = other / "realesrgan-x4plus.bin"
            weights.touch()
            with self.assertRaises(ValueError):
                upscale.model_path("x4plus", binary)
            weights.write_bytes(b"test")
            self.assertEqual(upscale.model_path("x4plus", binary), other)

            with self.assertRaises(ValueError):
                upscale.model_path("anime", binary)
            (other / "realesrgan-x4plus-anime.param").write_bytes(b"test")
            self.assertEqual(upscale.model_path("anime", binary), other)
            for suffix in ("param", "bin"):
                (other / f"realesr-animevideov3-x4.{suffix}").write_bytes(b"test")
            self.assertEqual(upscale.model_path("animevideo", binary), other)

    def test_filters_without_models(self):
        with tempfile.TemporaryDirectory() as empty:
            env = dict(os.environ, REALESRGAN_BIN=empty + "/none", REALESRGAN_MODELS=empty)
            command = [sys.executable, "-B", SCRIPTS / "doctor.py", "upscale", "--probe"]
            for method in ("nearest", "lanczos"):
                subprocess.run([*command, "--method", method], env=env, check=True, capture_output=True)
            result = subprocess.run([*command, "--method", "anime"], env=env, capture_output=True)
            self.assertEqual(result.returncode, 1)
